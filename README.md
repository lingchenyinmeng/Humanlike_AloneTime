# Humanlike_AloneTime · 独处时光（含学习）

电脑空着的时候，她自己找点事做。

不是弹通知，不是刷群。她会看一点电影、读一点书，或者只是发会儿呆写两句心里话。
所有「想」的事情都由**本机 Ollama 小模型**来想，不花外部 API 的钱；每一步都慢一点，
像真的在过日子。

> **v2.1.0：本地书 / 电影看完了，她会自己去开源网络找下一本 / 下一部。**
> 书来自 Project Gutenberg 公版书库（Gutendex 目录，优先中文公版小说）；
> 电影来自 Blender Studio 开源电影 / W3C 开放媒体 / NLUUG 的 Blender 镜像（CC-BY）。
> 只下公版书和 CC 授权电影，不碰盗版站；下载放在插件数据目录 `online/` 里。

> **v2.0.0：原 Humanlike_Learning 已并入本插件。**
> 独处活动多了一个「学点东西」：求知欲攒够了、今天还没学满时，她会在独处时去弄明白一件
> 最近好奇的事；学到的连同自己的看法写进记忆/知识库。原来的学习面板现在是本插件的
> **学习** 页面（`views/learning`），原 `/学习` 命令、`learn_about` / `my_learnings`
> 工具都还在。独处日志和学到的知识在同一个插件里。

## 她会干什么

| 活动 | 怎么做 | 本机 |
|---|---|---|
| 看一点电影 | 从电影文件夹里挑一部没看完的，按 `watch_chunk_seconds`（默认 90 秒）读字幕；没字幕就用本机 sherpa-onnx 听这一段的声音；让本机模型写一句感想，记下看到第几秒，下次接着看 | ffmpeg + 本地 ASR + Ollama |
| 读一点书 | 从书文件夹挑一本没读完的，读 `read_chars`（默认 1800 字）的一段，写一句读后想法，记下读到哪 | txt / md / epub（装了 PyMuPDF 还可读 pdf）+ Ollama |
| 学点东西 | 求知欲够了的时候，选一个最近好奇/被问住的题目，用默认模型 + 工具查资料，学完写进学习库、知识库和记忆；这次独处也会在独处日志里留一条「学习」 | 默认 provider（可关 `use_tools`） |
| 瞎摆弄 | 翻翻自己的插件、工具、旧文件，挑一样看看，写两句心里话（`tinker_enabled` 可关） | Ollama |
| 发会儿呆 | 什么都不拿，让本机模型写两三句自己的心里话 | Ollama |

一次只做一件小事；没看完的下次继续。一天最多 `max_sessions_per_day` 次（默认 6），
两次至少隔 `min_gap_minutes`（默认 30 分钟）。

「学点东西」是**独处时才会自动发生**的学习：原来学习插件独立的 10 分钟定时循环已关掉，
改由独处活动调度（`study_in_alone` 可关）。聊天里被问住 / 记忆插件递过来的「我不知道」
仍会 30 秒内走学习流程，属于急单，不等独处。

## 自己去开源网络找下一本 / 下一部（2.1.0）

本地 `book_dirs` / `movie_dirs` 里没有没读完 / 没看完的东西时，她会自己去开源网络找：

- **小说**：先查 Gutendex 的 Project Gutenberg 目录（`online_book_languages` 默认 `zh,en`，优先中文），
  筛公版小说；网络不通就退回内置公版书目（西遊記、紅樓夢、三國志演義、水滸傳、Pride and Prejudice……）。
  下载纯文本（没有纯文本就 EPUB），阅读前去掉 Gutenberg 的许可头。
- **电影**：查 NLUUG 的 Blender 开源电影镜像目录，再加 W3C 开放媒体直链；
  只拿 CC 授权、大小不超过 `online_movie_max_mb`（默认 60MB）的短片 / 预告。
  片库带中文简介、来源、授权；没有字幕时用简介兜底写独处感想（会告诉本机模型这是简介）。
- 找到候选后从里面随机挑一个（优先短的、没看过的；不额外耽误本机模型），再下载。
  下载后写进 `alone.db` 的 films / books，并写一份 `*.info.json` 记住来源与授权。
- 下载目录：
  - `data/plugin_data/Humanlike_AloneTime/online/movies/`
  - `data/plugin_data/Humanlike_AloneTime/online/books/`
- 在线失败会退避 `online_retry_minutes`（默认 30 分钟），不卡住每次独处；
  已经下过的记进 `online_*_seen`，不会反复下同一本 / 同一部。

安全边界：

- 只允许白名单 HTTPS 主机：`gutendex.com`、`www.gutenberg.org`、`ftp.nluug.nl`、`media.w3.org`；
- 只下公版 / CC 授权内容，不抓盗版小说 / 影视站；
- 有大小上限，zip 只按 basename 解出视频、拒绝 `../` 路径；下载的是数据，不执行。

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

## 学习（原 Humanlike_Learning）

给她的求知欲一条线：需求随时间涨（默认 `growth_per_hour=0.05`），到门槛（`need_threshold=0.6`）
就去学一件事，学完求知欲回落三成，学到的连同「她自己的看法」存进 `learning.db`。

- 题源：记忆里好奇/提问的原子 → 人格驱动力/常被提到的事 → 「我不知道」队列 → `topics` 话题池 → 内置话题。
- 学了会：写进 `learning.db`、可选带工具查资料（`use_tools` / `allowed_tools` / `deny_tools`）、
  写进 Humanlike_Memory 知识库（`feed_memory`）、学会后把「我不知道」标掉。
- 每天上限 `daily_cap`（默认 3）；连续失败会退避；也可以再学/深挖旧题。
- 聊天注入：最近学的 1~2 条（`inject_enabled` / `inject_count` / `inject_chars`）。
- 命令 `/学习` 看求知欲进度，`/学习 列表` 看最近学了什么。
- 工具 `learn_about(topic)` 当场学；`my_learnings()` 查最近学了什么。
- 学习面板：**Humanlike_AloneTime → 学习**（`views/learning`），查看求知欲、想学什么、
  学过的列表，也可以面板上点「现在学一个」。

合并后数据：
- `data/plugin_data/Humanlike_AloneTime/alone.db`（独处日志）
- `data/plugin_data/Humanlike_AloneTime/learning.db`（学习库，旧 `Humanlike_Learning` 的库已迁到这里）
- 旧 `plugin_data/Humanlike_Learning/learning.db` 仍留着当备份；其它插件读取学习库时先找新路径再回退旧路径。
- 原 `Humanlike_Learning` 插件目录已停用归档，不再单独加载。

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
- `study_in_alone` / `need_threshold` / `growth_per_hour` / `daily_cap`
- `topics` / `use_memory_curiosity` / `use_drives` / `use_tools` / `allowed_tools` / `deny_tools`
- `feed_memory` / `inject_enabled` / `inject_count` / `inject_chars` / `study_timeout`
- `online_enabled` / `online_books_enabled` / `online_movies_enabled`
- `online_book_languages` / `online_book_max_mb` / `online_movie_max_mb`
- `online_timeout_sec` / `online_retry_minutes`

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
- 在线找来的书 / 电影只来自白名单里的公版书 / CC 开源电影；只下载到插件 `online/` 缓存。
- 不调用任何付费接口——`LocalLLM` 会检查地址只允许本机/内网。
- 不操作鼠标键盘与窗口，画面也不截图；不打扰正在用电脑的人。
- 写 `alone.db` 和 `cache/` 临时音频，其余都只读。


## 日志面板（2.0）

在 AstrBot 后台插件页里打开 **Humanlike_AloneTime**，现在有两个页面：

**独处日志**（views/dashboard）：

- 现在是不是独处的时机：键鼠空闲 / 没人说话进度条、还差什么条件
- 今天独处了几次、累计日志、看完的电影 / 读完的书、学过东西的次数、悟到的道理
- 全部独处日志：按时间分组，按 电影 / 读书 / 学习 / 发呆 筛选，可搜片名、书名、感想
- 正在看 / 读 的电影书进度、最近从独处里悟到的道理

后端接口（前缀 /Humanlike_AloneTime/page）：
- GET overview：统计 + 实时独处条件 + 上次独处
- GET diary?kind=&q=&limit=&offset=：分页日志（可按类型/关键词筛选）
- GET media：电影、书、收获

只读数据，不产生独处行为、不改任何库。

**学习**（views/learning）：

- 求知欲进度、今天学了几次、想学什么（人格推过来的）、学过的列表（可按 学科 / 某人 / 技能 筛选）
- 面板「现在学一个」按钮
- 后端接口（前缀 /Humanlike_AloneTime/learning/page）：GET overview / learnings / drives，POST study / delete
