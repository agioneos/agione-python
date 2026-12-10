# AGI One Python 开发工具包（中文说明）

这是 **AGI One 实时语音**的官方 Python 开发工具包。一个包装下所有接入方式：

| 想做什么 | 用哪个 | 怎么装 |
|---|---|---|
| 在 Python 里直接连语音服务（异步） | `agione.connect()` | `pip install agione` |
| 让网页、手机 App 安全地连 | `agione.create_client_secret()`（临时钥匙） | `pip install agione` |
| 用 LiveKit 做语音智能体 | `agione.livekit.realtime_model()` | `pip install "agione[livekit]"` |
| 用 Pipecat 搭流水线 | `agione.pipecat.AGIOneRealtimeLLMService` | `pip install "agione[pipecat]"` |

服务兼容 OpenAI Realtime 协议，事件名、会话字段、工具调用的写法都一样。
需要 Python 3.10 以上（Pipecat 扩展要 3.11 以上）。

## 钥匙

在控制台 <https://realtime.agioneos.com/console> 建钥匙，放进环境变量
`AGIONE_API_KEY`；每个函数也都能直接传 `api_key=...`。

## 型号

| 预设 | 型号名 | 适合 |
|---|---|---|
| `"pro"`（默认） | `agione-realtime-1-pro` | 声音最像真人 |
| `"core"` | `agione-realtime-1-core` | 均衡，每次回答两三句 |
| `"go"` | `agione-realtime-1-go` | 最省钱 |

旧型号名继续可用，按对应的新型号计费：`"standard"` 和 `agione-realtime-1` 对应
Pro，`"fast"` 和 `agione-realtime-1-fast` 对应 Core，`agione-realtime-1-lite`
对应 Go。价格见[价格页](https://realtime.agioneos.com/pricing)。

默认声音是 `mei`（普通话女声）。用 `agione.list_voices()` 查全部声音，用
`voice="..."` 换。

## 直接连（核心客户端）

声音进出都是 **16 位 PCM、单声道、24 kHz** 原始数据。

```python
import asyncio
import agione
from agione import audio

async def main():
    async with agione.connect(model="core", instructions="你是一个友好的中文助手。", language="zh") as rt:
        for chunk in audio.chunks(audio.read_wav("问题.wav")):
            await rt.append_audio(chunk)
        await rt.append_audio(audio.silence(800))

        reply = b""
        async for event in rt:
            if event.type == "response.output_audio.delta":
                reply += event.audio
            elif event.type == "response.output_audio_transcript.delta":
                print(event.text, end="", flush=True)
            elif event.type == "response.done":
                break
        audio.write_wav("回答.wav", reply)

asyncio.run(main())
```

服务端自己判断用户说完没有，用户插话时自己停下。

常用方法：`append_audio` 送声音、`send_text` 发文字并要回答、`create_response`
马上要回答、`interrupt(played_ms=...)` 打断（给出已播放毫秒数时，把记录里的回答
裁到用户真正听到的位置）、`commit_audio` 手动结束一轮（关掉判停时用）、
`update_session` 中途改设置、`send` 发任意原始事件、`recv` / `async for` 收事件。

### 工具调用

给 `agione.Tool(..., handler=函数)`，开发工具包会自动执行函数、把结果送回、再要
后续回答。函数可以是普通函数或异步函数；函数出错会作为错误结果告诉模型，不会让会话
崩掉。没给函数的工具留给开发者自己处理（看 `response.done`，调用
`send_tool_output`）。

### 出错

`AuthenticationError`（钥匙没有/不对/作废）、`RealtimeError`（服务拒收会话或请求，
`.code` 如 `invalid_value`、`insufficient_quota` 余额用完）、`APIError`（其它接口
错误）、`ConnectionClosed`（连接断开）。服务不收的字段（如 `reasoning`、
`temperature`）在本地就报 `ValueError`，不用等服务端拒。

## 网页和手机：临时钥匙

正式钥匙绝不能放进网页或 App。在自己的服务器上换一个短命的临时钥匙（`ek_` 开头）
交给前端，前端拿它像正式钥匙一样连：

```python
secret = agione.create_client_secret(model="core", instructions="...", expires_in=600,
                                     safety_identifier="user-7f3a")
# 把 secret.value 和 secret.expires_at 返回给前端
```

会话设置会写进临时钥匙里。异步代码用 `await agione.acreate_client_secret(...)`。

## LiveKit

`agione.livekit.realtime_model("core", language="zh")` 返回 LiveKit 自带的
`openai.realtime.RealtimeModel`，已经填好地址、型号、钥匙和 `mei` 声音；服务不收的
选项（`reasoning`、`temperature`）会被去掉并给出警告，其它选项照传。

## Pipecat

`agione.pipecat.AGIOneRealtimeLLMService(model="pro")` 和 Pipecat 的
`OpenAIRealtimeLLMService` 用法一样，换成了 AGI One 的默认值，并且内建防
「第一句回答两次」：流水线不送开场 `LLMRunFrame` 时，Pipecat 原本会把用户第一句
再发一遍、让助手再答一遍，这里只答一次。

## 其它

`agione.list_voices()` 查声音，`agione.get_usage()` 查余额用量（要正式钥匙）。
`agione.audio` 里有读写 WAV、切块、静音等小工具。环境变量 `AGIONE_BASE_URL`
可以换服务地址（默认 `https://realtime.agioneos.com/v1`）。

示例在 `examples/`；开发时 `pip install -e ".[test,livekit,pipecat]"` 后跑
`pytest`，测试全部不联网。

许可证：MIT。
