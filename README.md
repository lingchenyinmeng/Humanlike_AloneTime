# Humanlike_AloneTime · 独处时光

电脑空着的时候，她自己找点事做。

不是弹通知，不是刷群。她会看一点电影、读一点书，或者只是发会儿呆写两句心里话。
所有「想」的事情都由**本机 Ollama 小模型**来想，不花外部 API 的钱；每一步都慢一点，
像真的在过日子。

## 她会干什么

| 活动 | 怎么做 | 本机 |
|---|---|---|
| 看一点电影 | 从电影文件夹里挑一部没看完的，按 `watch_chunk_seconds`（默认 90 秒）读字幕；没字幕就用本机 sherpa-onnx 听这一段的声音；让本机模型写一句感想，记下看到第几秒，下次接着看 | ffmpeg + 本地 ASR + Ollama |
| 读一点书 | 从书文件夹挑一本没读完的，读 `read_chars`（默认 1800 字）的一段，写一句读后想法，记下读到哪 | txt / md / epub（装了 PyMuPDF 还可读 pdf）+ Ollama |
| 发会儿呆 | 什么都不拿，让本机模型写两三句自己的心里话 | Ollama |

一次只做一件小事；没看完的下次继续。一天最多 `max_sessions_per_day` 次（默认 6），
两次至少隔 `min_gap_minutes`（默认 30 分钟）。

## 什么时候她才会动手

- 键鼠停止输入超过 `idle_start_minutes`（默认 20 分钟，Windows `GetLastInputInfo`）。
- 最近 `chat_quiet_minutes`（默认 15 分钟）里没有人（默认只算主人）找她说话。
- 她不是正在忙别的独处活动。

只要人回来了，下一次检查就不会再开始；正在等的模型调用结束后也会把这次记成「被打断」并收手。
**不会动鼠标键盘、不会开关程序窗口、不会发消息打扰你**——只读本机的电影/书文件和临时音频，
写自己的小账本。

## 日记与回忆

- 每次做了什么写进 `alone.db` 的 `diary` 表，带时间、活动、标题、感想。
- 下一轮聊天时，会有一小句「你最近独处时看了/读到了…」的注入（`inject_recent_enabled`，可关）。
- 工具 `my_alone_time`：被问「你平时自己做什么」「你刚才在干嘛」时可以查最近的独处日记。
- 命令 `/独处`：看她最近独处做了什么；`/独处 来一次`：马上自己找点事做（不等空闲）。

## 要准备什么

1. **本机 Ollama**（默认 `http://127.0.0.1:11434`）里拉一个中文小模型，例如：
   ```
   ollama pull qwen2.5:7b
   ```
   然后把 `local_model` 填成它。插件**只允许 localhost / 内网地址**，配置外部 API 会拒绝。
   用完模型默认 `local_keep_alive=0s`，释放显存给 Breeze 语音和其他任务。
2. **电影文件夹**：`movie_dirs` 填路径（多个用 `;` 或换行）。同名的 `.srt/.ass/.vtt/.txt` 字幕会被优先读取；
   没字幕时需要本机 ASR（默认在 ffmpeg 旁边的 asr 文件夹找）。
3. **电子书文件夹**：`book_dirs` 填路径。支持 `.txt`、`.md`、`.epub`；`.pdf` 需要 `pip install pymupdf`。
4. `ffmpeg_path` 指向 ffmpeg.exe；`asr_dir` 指向有 `sherpa-onnx-offline.exe + model.int8.onnx + tokens.txt` 的文件夹。
   留空会自动在 ffmpeg 旁边找。

## 配置项

见 `_conf_schema.json`。主要项：

- `idle_start_minutes` / `chat_quiet_minutes` / `check_interval_minutes`
- `min_gap_minutes` / `max_sessions_per_day`
- `movie_dirs` / `book_dirs` / `watch_chunk_seconds` / `read_chars`
- `local_base_url` / `local_model` / `local_timeout_sec` / `local_num_ctx` / `local_keep_alive`
- `inject_recent_enabled` / `owner_qq`

## 跟记忆、人格插件联调

- 每次独处结束写两条到 Humanlike_Memory：
  - 一条**事件原子**（evidence=亲历、origin=alone_time）：聊天时可检索到「今天电脑空着时我看了/读了什么」。
  - 一条**知识库记录**（category=self → 标签「经历」，source=独处时光）：把今天做的事、感想和收获放进知识库。
- 读书/看电影/发呆时，本机模型会额外写一句「收获：」——从内容里悟到的道理（例如读完心学 →「遇事要有一颗平常心」）。收获存在 `alone.db` 的 `lessons` 表。
- Humanlike_Personality 会：
  - 每次人格演化时读最近 7 天独处日记 + 14 天收获，写进人格归纳提示词；
  - 每次驱动力刷新时读最近 3 天日记 + 7 天收获；
  - 聊天时立刻注入「你最近独处时悟到的」最多 3 条，让刚学到的道理马上体现在说法和做法里；
  - 读的时间越长、次数越多，越会慢慢影响她的人格与内驱。

## 安全边界

- 只读电影、书、本机模型输出；不删除、不改文件、不执行下载。
- 不调用任何付费接口——`LocalLLM` 会检查地址只允许本机/内网。
- 不操作鼠标键盘与窗口，画面也不截图；不打扰正在用电脑的人。
- 写 `alone.db` 和 `cache/` 临时音频，其余都只读。


## 日志面板（1.3.0）

在 AstrBot 后台插件页里打开 **Humanlike_AloneTime → 独处日志**（views/dashboard），可以看到：

- 现在是不是独处的时机：键鼠空闲 / 没人说话进度条、还差什么条件
- 今天独处了几次、累计日志、看完的电影 / 读完的书、悟到的道理
- 全部独处日志：按时间分组，按 电影 / 读书 / 发呆 筛选，可搜片名、书名、感想
- 正在看 / 读 的电影书进度、最近从独处里悟到的道理

后端接口（前缀 /Humanlike_AloneTime/page）：
- GET overview：统计 + 实时独处条件 + 上次独处
- GET diary?kind=&q=&limit=&offset=：分页日志（可按类型/关键词筛选）
- GET media：电影、书、收获

只读数据，不产生独处行为、不改任何库。
