# Embedin plugin

Upload a user-selected local video, image, or PDF to your Embedin media library from Hermes.
Video is sent to Bunny Stream and remains processing until encoding finishes. Images and PDFs
are uploaded to S3 and registered in the media library. Uploads do not create courses or request
transcription.

## Requirements

- An Embedin API deployment with the experimental MCP integration and the required MCP scopes enabled.
  The API changes accompanying this plugin must be deployed first; the MCP feature flag defaults to off.
- Hermes Agent with native plugins and `ctx.call_mcp` (tested with v1.0.8).
- `ffprobe` on the Hermes host for video duration validation.
- Hermes and the selected local file must be on the same machine. The plugin supports MP4, MOV, WebM,
  JPG, PNG, WebP, GIF, and PDF; files must be nonempty and at most 1 GiB. Videos must be at most 30 minutes.
  The plugin checks video duration locally; the MCP API cannot independently enforce the video duration
  or the actual transfer size through Bunny's presigned TUS credentials.

## Setup

Install this repository as a Hermes plugin, enable it, and restart Hermes. For a published Git repository:

```sh
hermes plugins install Embedin/hermes-plugin
hermes plugins enable embedin
```

For local development, link this repository as `~/.hermes/plugins/embedin`; the directory name
must be `embedin` because Hermes uses it as the plugin ID.

If upgrading from `embedin-upload`, disable the old plugin, install or link the new plugin under
`embedin`, enable it, and restart Hermes. During `/embedin-connect`, review and approve copying
the old settings and MCP server grants to the new ID. Existing `embedin` settings take precedence;
the old settings remain untouched. Do not enable both versions at once.

In a Hermes chat, choose **/embedin-connect** from the slash-command menu. If no server named
`embedin` exists, the command creates a production connection by default. Use
`/embedin-connect development` or `/embedin-connect local` to select another environment.
Without an argument, an existing connection is preserved. If an explicit environment switches
an existing connection, approval clears its saved OAuth sign-in before updating the URL.
Review the displayed permissions and run the exact confirmation command shown to grant access.
If the configuration changes before confirmation, review it again. Then sign in through Hermes
MCP Connections and restart Hermes to load the connection. Environment-managed URLs and custom
authentication settings must be updated manually. The
development URL is `https://app-dev.embedin.com/api/mcp`; the matching API and frontend changes
must be deployed and MCP enabled.

New connections request `media:read`, `media:upload`, `transcripts:read`, `courses:read`,
`courses:published:create`, and `courses:embed:write`. For an existing connection, setup preserves
its settings and scopes, adding `media:upload` if its scopes are explicitly configured. Other
server grants are preserved. If the existing connection has no explicitly configured scopes,
check in Hermes MCP Connections that it grants `media:upload`.

The grant gives the plugin access to every tool exposed by that MCP server, not just uploads.
Only allow a server you trust. Reconnecting replaces the current OAuth login; to sign in,
use Hermes MCP Connections. Ensure the
`begin_media_upload` and `finish_media_upload` MCP tools are enabled if you use a tool allowlist.
If the command is unavailable, update Hermes and restart it after enabling the plugin.
The setup uses Hermes v1.0.8 configuration and connection APIs, which are not part of its public
plugin API and may change in a future Hermes release. These private imports also prevent publication
to the Hermes plugin catalog under its current public-API rule.

Ask Hermes, for example: “Upload `/absolute/path/lesson.mp4` to my Embedin media library.”
Confirm the exact file when asked. The plugin can read local files accessible to the Hermes process;
only install it in a trusted environment. MCP upload credentials are temporary but sensitive; do not
share tool responses containing them. File contents are sent to Embedin's configured storage providers.

## Media and course management

The plugin includes the `embedin:embedin` skill for uploading and listing media and creating courses.
It requires the Embedin MCP connection and the tools and scopes needed for the requested operation.
Course publication still requires your approval.

## Course websites

The plugin includes the `embedin:course-website` skill. Ask Hermes, for example: "Create a landing
page and a separate course page for one of my Embedin courses." It will use the Embedin MCP connection
and your chosen publishing service; here.now can be used when its skill is available.

After this version is published to the Git repository, users can also install the skill separately:

```sh
hermes skills install https://raw.githubusercontent.com/Embedin/hermes-plugin/main/skills/course-website/SKILL.md
```

The standalone skill does not install the plugin or connect an account. Configure Embedin in Hermes
Connections with `courses:read` and `courses:embed:write`, and install a publishing skill such as
`here-now` separately. Restart Hermes after installation.

Uploads that fail or time out can leave incomplete media records. Check the media library before
retrying to avoid duplicates. Uploaded videos may take time to finish processing. Hermes logout removes
local tokens, but account-level server-side connection revocation is not yet available. The MCP
integration is experimental and should remain disabled in production until its documented release
blockers are addressed.
