import copy
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("embedin_plugin", Path(__file__).parents[1] / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class FakeStore:
    def __init__(self, config, raw_config=None):
        self.config = config
        self.raw_config = config if raw_config is None else raw_config
        self.writes = []

    def cas_version(self):
        return "version"

    def read(self, layer, **kwargs):
        return copy.deepcopy(self.raw_config if layer == "raw" else self.config)

    def patch_keys(self, **kwargs):
        self.writes.append(kwargs)


class FakeContext:
    def __init__(self, *choices):
        self.choices = iter(choices)
        self.questions = []

    def ask_choice(self, question, choices):
        self.questions.append(question)
        return next(self.choices)


class ConnectTests(unittest.TestCase):
    def test_skills_are_discoverable_from_plugin(self):
        from hermes_cli.plugins import PluginManager
        from hermes_cli.plugins_manifest import PluginManifest

        with TemporaryDirectory() as directory:
            manager = PluginManager(scope_key=directory)
            manifest = PluginManifest(
                name="embedin", key="embedin", source="user",
                path=str(Path(__file__).parents[1]),
            )
            try:
                manager._load_plugin(manifest)
                for name, tool in (
                    ("embedin:embedin", "embedin_upload_file"),
                    ("embedin:course-website", "configure_course_website"),
                ):
                    with self.subTest(skill=name):
                        skill = manager.find_plugin_skill(name)
                        self.assertIsNotNone(skill)
                        self.assertTrue(skill.is_file())
                        self.assertIn(tool, skill.read_text())
            finally:
                manager.unload()

    def test_plugin_toolset_does_not_shadow_mcp_server(self):
        from tools.registry import ToolRegistry
        from tools import toolsets

        registry = ToolRegistry()

        class RegistrationContext:
            def register_skill(self, *args, **kwargs):
                pass

            def register_command(self, *args, **kwargs):
                pass

            def register_tool(self, **kwargs):
                registry.register(**kwargs)

        plugin.register(RegistrationContext())
        registry.register(
            name="mcp__embedin__list_media",
            toolset="mcp-embedin",
            schema={"name": "mcp__embedin__list_media"},
            handler=lambda args: None,
        )
        registry.register_toolset_alias("embedin", "mcp-embedin")
        with patch.object(toolsets, "_registry", return_value=registry):
            self.assertIn("mcp__embedin__list_media", toolsets.get_toolset("embedin")["tools"])
            self.assertIn("embedin_upload_file", toolsets.get_toolset("embedin-upload")["tools"])

    def test_new_connection_requires_consent_and_can_sign_in(self):
        store = FakeStore({})
        ctx = FakeContext("allow", "signin")
        logins = []
        result = plugin._connect(ctx, store, lambda: logins.append(True))
        changes = store.writes[0]
        self.assertEqual(changes["expected_version"], "version")
        self.assertEqual(changes["set_keys"]["mcp_servers.embedin"], {
            "url": "https://app.embedin.com/api/mcp",
            "auth": "oauth",
            "oauth": {"scope": "media:read media:upload transcripts:read courses:read courses:published:create courses:embed:write"},
        })
        self.assertEqual(changes["set_keys"]["plugins.entries.embedin.mcp_allowlist"], ["embedin"])
        self.assertIn("every tool", ctx.questions[0])
        self.assertIn("courses:embed:write", ctx.questions[0])
        self.assertEqual(len(ctx.questions), 2)
        self.assertEqual(logins, [True])
        self.assertIn("sign-in completed", result)
        self.assertIn("Restart Hermes", result)

    def test_cancel_does_not_change_config_or_sign_in(self):
        store = FakeStore({})
        ctx = FakeContext("cancel")
        logins = []
        result = plugin._connect(ctx, store, lambda: logins.append(True))
        self.assertIn("cancelled", result)
        self.assertEqual(store.writes, [])
        self.assertEqual(logins, [])

    def test_existing_scopes_and_server_grants_are_preserved(self):
        config = {
            "mcp_servers": {
                "embedin": {
                    "url": "http://localhost:12000/api/mcp",
                    "auth": "oauth",
                    "oauth": {"scope": "media:read courses:read"},
                },
            },
            "plugins": {"entries": {"embedin": {"mcp_allowlist": ["other"]}}},
        }
        store = FakeStore(config)
        result = plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"))
        changes = store.writes[0]["set_keys"]
        self.assertEqual(changes["mcp_servers.embedin.oauth.scope"], "media:read courses:read media:upload")
        self.assertEqual(changes["plugins.entries.embedin.mcp_allowlist"], ["other", "embedin"])
        self.assertNotIn("mcp_servers.embedin", changes)
        self.assertIn("Sign in", result)

    def test_unspecified_scope_is_not_replaced(self):
        store = FakeStore({"mcp_servers": {"embedin": {"url": "https://app.embedin.com/api/mcp", "auth": "oauth"}}})
        result = plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"))
        self.assertNotIn("mcp_servers.embedin.oauth.scope", store.writes[0]["set_keys"])
        self.assertIn("no explicit OAuth scope", result)

    def test_environment_managed_scope_is_not_overwritten(self):
        server = {"url": "https://app.embedin.com/api/mcp", "auth": "oauth"}
        merged = {"mcp_servers": {"embedin": {**server, "oauth": {"scope": "courses:read"}}}}
        raw = {"mcp_servers": {"embedin": {**server, "oauth": {"scope": "${EMBEDIN_SCOPES}"}}}}
        store = FakeStore(merged, raw)
        with self.assertRaisesRegex(plugin.ConnectError, "environment-managed"):
            plugin._connect(FakeContext(), store, lambda: None)
        self.assertEqual(store.writes, [])

    def test_missing_choice_and_authentication_failure_are_explicit(self):
        store = FakeStore({})
        self.assertIn("cancelled", plugin._connect(FakeContext(None), store, lambda: None))
        self.assertEqual(store.writes, [])
        def fail_login():
            raise RuntimeError("login failed")
        result = plugin._connect(FakeContext("allow", "signin"), store, fail_login, "local")
        self.assertIn("sign-in did not complete", result)

    def test_explicit_environment_creates_selected_connection(self):
        for environment, url in (
            ("development", "https://app-dev.embedin.com/api/mcp"),
            ("local", "http://localhost:12000/api/mcp"),
        ):
            with self.subTest(environment=environment):
                store = FakeStore({})
                plugin._connect(FakeContext("allow", "later"), store, lambda: None, environment)
                self.assertEqual(store.writes[0]["set_keys"]["mcp_servers.embedin"]["url"], url)

    def test_explicit_environment_does_not_replace_existing_connection(self):
        config = {"mcp_servers": {"embedin": {
            "url": "https://app.embedin.com/api/mcp", "auth": "oauth",
        }}}
        store = FakeStore(config)
        with self.assertRaisesRegex(plugin.ConnectError, "does not use development"):
            plugin._connect(FakeContext(), store, lambda: None, "development")
        self.assertEqual(store.writes, [])

    def test_command_passes_valid_environment_and_rejects_invalid_arguments(self):
        ctx = FakeContext()
        ctx.plugin_id = "embedin"
        with patch.object(plugin, "_connect", return_value="connected") as connect:
            with patch("hermes_cli.config_store.ConfigStore.active", return_value="store"):
                self.assertEqual(plugin._connect_command(ctx, " development "), "connected")
                self.assertEqual(connect.call_args.args[3], "development")
                self.assertEqual(plugin._connect_command(ctx, ""), "connected")
                self.assertIsNone(connect.call_args.args[3])
        self.assertIn("Usage:", plugin._connect_command(ctx, "staging"))

    def test_untrusted_or_invalid_server_is_not_granted(self):
        for server in (None, {"url": "http://remote.example/api/mcp", "auth": "oauth"}):
            with self.subTest(server=server):
                store = FakeStore({"mcp_servers": {"embedin": server}})
                with self.assertRaises(plugin.ConnectError):
                    plugin._connect(FakeContext(), store, lambda: None)
                self.assertEqual(store.writes, [])

    def test_existing_grant_does_not_rewrite_configuration(self):
        config = {
            "mcp_servers": {"embedin": {
                "url": "https://app.embedin.com/api/mcp",
                "auth": "oauth",
                "oauth": {"scope": "media:read media:upload"},
            }},
            "plugins": {"entries": {"embedin": {"mcp_allowlist": ["other", "embedin"]}}},
        }
        store = FakeStore(config)
        plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"))
        self.assertEqual(store.writes, [])

    def test_real_config_store_preserves_existing_settings(self):
        from hermes_cli.config_store import ConfigStore

        with TemporaryDirectory() as directory:
            store = ConfigStore.for_home(directory)
            store.patch_keys(set_keys={
                "mcp_servers.embedin": {
                    "url": "https://app-dev.embedin.com/api/mcp",
                    "auth": "oauth",
                    "oauth": {"scope": "courses:read"},
                },
                "plugins.entries.embedin.mcp_allowlist": ["other"],
                "plugins.entries.embedin.settings.example": "preserve",
            })
            plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"))
            config = store.read("raw", on_error="raise")
            self.assertEqual(config["mcp_servers"]["embedin"]["oauth"]["scope"], "courses:read media:upload")
            self.assertEqual(config["plugins"]["entries"]["embedin"]["mcp_allowlist"], ["other", "embedin"])
            self.assertEqual(config["plugins"]["entries"]["embedin"]["settings"]["example"], "preserve")

    def test_real_config_store_creates_new_connection(self):
        from hermes_cli.config_store import ConfigStore

        with TemporaryDirectory() as directory:
            store = ConfigStore.for_home(directory)
            plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"), "development")
            config = store.read("raw", on_error="raise")
            self.assertEqual(config["mcp_servers"]["embedin"]["oauth"]["scope"], " ".join(plugin._SCOPES))
            self.assertEqual(config["plugins"]["entries"]["embedin"]["mcp_allowlist"], ["embedin"])

    def test_legacy_settings_and_grants_are_merged_after_consent(self):
        from hermes_cli.config_store import ConfigStore

        with TemporaryDirectory() as directory:
            store = ConfigStore.for_home(directory)
            store.patch_keys(set_keys={
                "mcp_servers.embedin": {"url": "https://app.embedin.com/api/mcp", "auth": "oauth"},
                "plugins.entries.embedin-upload": {
                    "mcp_allowlist": ["embedin", "old-server"],
                    "settings": {"shared": "old", "nested": {"old": True}},
                },
                "plugins.entries.embedin": {
                    "mcp_allowlist": ["new-server"],
                    "settings": {"shared": "new", "nested": {"new": True}},
                },
            })
            ctx = FakeContext("allow", "later")
            plugin._connect(ctx, store, lambda: self.fail("unexpected sign-in"))
            entries = store.read("raw", on_error="raise")["plugins"]["entries"]
            self.assertEqual(entries["embedin"]["mcp_allowlist"], ["new-server", "embedin", "old-server"])
            self.assertEqual(entries["embedin"]["settings"], {
                "shared": "new", "nested": {"old": True, "new": True},
            })
            self.assertEqual(entries["embedin-upload"]["settings"]["shared"], "old")
            self.assertIn("old-server", ctx.questions[0])

    def test_legacy_migration_cancelled_without_changes(self):
        config = {
            "mcp_servers": {"embedin": {"url": "https://app.embedin.com/api/mcp", "auth": "oauth"}},
            "plugins": {"entries": {"embedin-upload": {"mcp_allowlist": ["other"]}}},
        }
        store = FakeStore(config)
        ctx = FakeContext("cancel")
        self.assertIn("cancelled", plugin._connect(ctx, store, lambda: self.fail("unexpected sign-in")))
        self.assertIn("other", ctx.questions[0])
        self.assertEqual(store.writes, [])

    def test_legacy_migration_preserves_environment_managed_settings(self):
        server = {"url": "https://app.embedin.com/api/mcp", "auth": "oauth"}
        merged = {
            "mcp_servers": {"embedin": server},
            "plugins": {"entries": {"embedin-upload": {
                "mcp_allowlist": ["other"], "settings": {"value": "resolved"},
            }}},
        }
        raw = {
            "mcp_servers": {"embedin": server},
            "plugins": {"entries": {"embedin-upload": {
                "mcp_allowlist": ["${SERVER_NAME}"], "settings": {"value": "${SETTING}"},
            }}},
        }
        store = FakeStore(merged, raw)
        plugin._connect(FakeContext("allow", "later"), store, lambda: self.fail("unexpected sign-in"))
        migrated = store.writes[0]["set_keys"]["plugins.entries.embedin"]
        self.assertEqual(migrated["mcp_allowlist"], ["${SERVER_NAME}", "embedin"])
        self.assertEqual(migrated["settings"]["value"], "${SETTING}")

    def test_old_installation_directory_requires_rename(self):
        ctx = FakeContext()
        ctx.plugin_id = "embedin-upload"
        self.assertIn("Install and enable", plugin._connect_command(ctx, ""))
