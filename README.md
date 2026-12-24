# Embedin upload plugin

Upload a user-selected local video, image, or PDF to your Embedin media library from Hermes.
Video is sent to Bunny Stream and remains processing until encoding finishes. Images and PDFs
are uploaded to S3 and registered in the media library. Uploads do not create courses or request
transcription.

## Requirements

- An Embedin API deployment with the experimental MCP integration and the required MCP scopes enabled.
  The API changes accompanying this plugin must be deployed first; the MCP feature flag defaults to off.
- Hermes Agent with native plugins and `ctx.call_mcp` support (tested with the v1.0.8 plugin validator).
- `ffprobe` on the Hermes host for video duration validation.
- Hermes and the selected local file must be on the same machine. The plugin supports MP4, MOV, WebM,
  JPG, PNG, WebP, GIF, and PDF; files must be nonempty and at most 1 GiB. Videos must be at most 30 minutes.
  The plugin checks video duration locally; the MCP API cannot independently enforce the video duration
  or the actual transfer size through Bunny's presigned TUS credentials.

## Setup

Install this repository as a Hermes plugin, enable it, and restart Hermes. For a published Git repository:

```sh
hermes plugins install Embedin/hermes-plugin
hermes plugins enable embedin-upload
```

In the Hermes profile's `config.yaml`, configure the Embedin MCP server and grant the plugin access to it:

```yaml
mcp_servers:
  embedin:
    url: https://app-dev.embedin.com/api/mcp
    auth: oauth
    oauth:
      scope: media:read media:upload transcripts:read courses:read courses:published:create courses:embed:write
plugins:
  enabled:
    - embedin-upload
  entries:
    embedin-upload:
      mcp_allowlist:
        - embedin
```

This production URL requires the matching API and frontend proxy changes to be deployed and MCP enabled;
it has not yet been verified in production. For another deployment, use its app origin and `/api/mcp`. Then run
`hermes mcp login embedin` and approve the requested permissions in Embedin. If the connection already uses other scopes, include the scopes
you still need and reconnect. Ensure the `begin_media_upload` and `finish_media_upload` MCP tools
are enabled if you use a tool allowlist.

### Grant the plugin access to Embedin

Hermes requires a separate, explicit grant for the plugin to use the MCP connection. If you did not
add the `mcp_allowlist` above, run:

```sh
hermes config set --force plugins.entries.embedin-upload.mcp_allowlist '[embedin]'
```

Verify it with `hermes config get plugins.entries.embedin-upload.mcp_allowlist`. If an existing
allowlist contains other servers you want to keep, edit it with `hermes config edit` instead: the
command above replaces the entire list.

This grant gives the plugin access to every tool exposed by that MCP server, not just uploads. Only
grant access to a server you trust, and request only the OAuth scopes you need. If Hermes reports that
the plugin has not been granted access, check that the server is named `embedin` and the grant is in
the active Hermes profile, then restart Hermes and retry.

Ask Hermes, for example: “Upload `/absolute/path/lesson.mp4` to my Embedin media library.”
Confirm the exact file when asked. The plugin can read local files accessible to the Hermes process;
only install it in a trusted environment. MCP upload credentials are temporary but sensitive; do not
share tool responses containing them. File contents are sent to Embedin's configured storage providers.

Uploads that fail or time out can leave incomplete media records. Check the media library before
retrying to avoid duplicates. Uploaded videos may take time to finish processing. Hermes logout removes
local tokens, but account-level server-side connection revocation is not yet available. The MCP
integration is experimental and should remain disabled in production until its documented release
blockers are addressed.
