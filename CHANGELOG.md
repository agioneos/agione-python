# Changelog

## 0.1.1

- New model names: `"pro"` (default, `agione-realtime-1-pro`), `"core"` (`agione-realtime-1-core`)
  and `"go"` (`agione-realtime-1-go`), plus `Model.PRO`, `Model.CORE` and `Model.GO`.
- Earlier names keep working and resolve to the new models: `"standard"` / `agione-realtime-1` → Pro,
  `"fast"` / `agione-realtime-1-fast` → Core, `agione-realtime-1-lite` → Go. `Model.STANDARD` and
  `Model.FAST` are aliases of `Model.PRO` and `Model.CORE`.
- Applies to the core client, client secrets, `agione.livekit` and `agione.pipecat`.

## 0.1.0

- Async realtime voice client (`agione.connect`) with standard/fast presets, tools, interruption.
- Client secrets, voices and usage helpers.
- LiveKit Agents factory (`agione[livekit]`) and Pipecat service (`agione[pipecat]`) that answers the first spoken turn once.
