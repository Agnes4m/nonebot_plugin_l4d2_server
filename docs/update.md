<!-- markdownlint-disable MD026 MD031 MD033 MD036 MD041 MD046 -->

## 更新记录

### 1.4.3

- 默认查服图片新增本页在线服务器数、玩家人数和容量汇总。每张卡片用进度条表示人数占比，容量异常时隐藏进度条。

#### 修复：服务器列表出图在旧渲染器上排版错乱

旧版 litehtml（随老版本 `nonebot-plugin-htmlkit` 带下来、或发行版自带的更老
lib）有几处 CSS 支持缺口，表现在 `云` 这类服务器列表图上：

- 状态胶囊（无人 / 缺人 / 未满 / 已满）整块不见；
- 地图名从居中变成贴右对齐；
- 长服务器名不出现省略号，直接顶出卡片被硬切；
- 人数与平台 / VAC 图标整排消失。

三处改动让模板不再依赖这些能力，新旧渲染器出图一致：

- `render/server_list.py` 新增 `_clip()` 并注册为 Jinja2 的 `clip` 过滤器。
  `text-overflow: ellipsis` 旧版 litehtml 不实现，改在 Python 侧按字符数截断，
  尾部补 `...`；服务器名（23 字符）和玩家名（沿用原长度）都用它。
- `render/templates/normal.html` 把状态胶囊从
  `<label class="switch"><span class="slider"><span class="lock"><span class="status_text">`
  四层嵌套里提出来，作为独立的 `<div class="status_line">` 一行；同时删掉
  🌎 / 🔴🟢🟡🔵 等 emoji 字形依赖（没有 emoji 字体的机器上这些会整块消失），
  改成纯颜色区分。
- `render/templates/style.css` 去掉 `.switch` / `.slider` / `.lock` 等已无引用的
  规则，把 `.server-meta` 的 `float: right` 换成 `display: inline-block`（旧版
  litehtml 在 float 容器里再 float 右对齐的 `<img>` 会把图标整个丢掉），
  并删掉重复的 `.server-meta` 定义。

验证：用 `nonebot-plugin-htmlkit==0.1.0rc1`（当前最低可用版本的上一代）和
`0.1.0rc5` 分别渲染同一组数据，两者排版一致（三列卡片、彩色胶囊、名字省略号、
图标在位）。

#### 新增：出图后端可选，支持回退到 Playwright（Chromium）

litehtml 的排版和浏览器总有细差，同一份模板在不同机器上仍可能出现位置偏移。
现在可以按机器选用 Chromium 出图，两条后端并存、失败自动回落。

- 新增 `render/engine.py`：
  - `playwright_available()` 只用 `importlib.util.find_spec` 探测，**不在模块顶层
    import `nonebot_plugin_htmlrender`**——后者在 import 时就注册启动钩子拉
    Chromium，即使选了 litehtml 也会被迫下载浏览器。
  - `resolve_engine()` 读 `L4_RENDER_ENGINE`（`auto` / `litehtml` / `playwright`），
    `playwright` 但依赖缺失时打 warning 回退 litehtml，未知值一律 litehtml。
  - `render_with_playwright()` 适配 htmlrender 0.6.7 的参数名（`type` / `quality`
    / `template_path`，与 htmlkit 的 `image_format` / `jpeg_quality` / `base_url`
    不同），`viewport` 固定 920 宽对齐 litehtml 的 `max_width`。
- `render/server_list.py` 的 `_screenshot()` 拆出 `_render_once(engine, content)`：
  playwright 抛异常时 warning 说明常见原因（没跑 `playwright install chromium`、
  缺 `libnss3` / `libatk` / `libgbm`），随后**直接穿透到 litehtml**，不会因为
  Chromium 崩了就整张图不出。
- 新增配置 `L4_RENDER_ENGINE`（默认 `auto`）。`auto` = 装了 htmlrender + playwright
  就用 Chromium，否则 litehtml。
- 启动时打一行 `[l4] 出图后端：...`，远程排障时看这行就知道实际走的哪条路。

验证：本机把 Edge 当 Chromium（`HTMLRENDER_BROWSER_EXECUTABLE_PATH` 指向
`msedge.exe`），`L4_RENDER_ENGINE=playwright` 出图正常——三列卡片、胶囊、玩家
时长、平台 / VAC 图标都在；故意让它失败时会回落 litehtml 并出图。
`nonebot-plugin-htmlrender` 未安装时 `resolve_engine()` 返回 litehtml，
`describe_engine()` 会写明缺少哪个包。

### 1.4.2

#### 修复：`SUPERUSER` 权限配置拼写错误，导致所有管理指令失效

部署方 `.env` 里写的是 `SUPERUSER=[735803792]`（单数），但 NoneBot 2.x 只认
`SUPERUSERS`（复数）。结果是 `config.superusers` 恒为空集，所有带
`permission=SUPERUSER` 的指令（含 `l4img` / `l4刷新组` / `l4添加服务器` 以及
新增的热力图 / 趋势 / 热门地图）全部无法进入 handler，表现为「发了没反应」。

- 修正为 `SUPERUSERS=["735803792"]`（注意 QQ 号要写成字符串，pydantic 字段类型是
  `set[str]`）。
- `l4热力图` / `l4趋势` / `l4热门地图` 三个历史查询是只读的，改为**全员可用**
  （和 `l4find` 一致），去掉 `permission=SUPERUSER`；帮助图里三项同步移到
  「基础服务」。

#### 历史数据终于有地方看了：在线趋势折线图 + 热门地图排行

此前 `history.db` 一直在写入，但唯一读取它的 `l4热力图` 是「星期 × 小时」的
ASCII 字符图，信息密度极低（最活跃的服在 168 个格子里也只点亮 4 个），数据基本白存。

- 新增 `l4趋势 <组> [天数]`（别名 `l4_trend` / `l4trend` / `l4趋势图`，全员可用）：
  按真实采样时间轴画**整组**在线总人数折线（`render/chart.py`，纯 PIL，不依赖
  litehtml）。组内每台服在 1 小时桶内先取平均再相加，避免热服加密采样的
  多个样本被重复计入。
  **x 轴按时间戳线性映射而不是等宽分桶**——历史采样是每小时 1 个点，如果按
  「天数 → 固定桶数」画，每个样本都会落在空桶里，图上是零散孤点甚至全空。
  相邻样本间隔超过中位数 3 倍才断线，避免把「中间没采到」画成掉线。
  y 轴刻度强制取整数（1/2/5/10/…），此前直接 peak/4 会打出 `5 4 2 1 0`
  这种重复数字。样本 < 6 个时图上补一句「样本较少，仅供参考」。
- `l4热力图 <组> [天数]`（别名 `l4_heatmap` / `l4heatmap`，全员可用）也改为
  **整组**维度：每 (星期, 小时) 格子内各服先取平均再求和，样本数记参与求和的
  服务器数（原来只支持单服 `<id>`）。同时从 ASCII 字符图升级为 **PIL 热力图
  （960×460 JPEG）**：7×24 色块按人数渐变着色（暗蓝灰 → 青 → 黄 → 橙），
  亮色块上数字自动改用深色字；单台服的格子（参与服务器数<2）不显示数字。
  与趋势图共用 `render/chart.py` 的字体与 JPEG 配置，不依赖 litehtml。
- 新增 `l4热门地图 [组] [天数]`（别名 `l4_topmaps` / `l4topmaps` / `l4地图排行`，
  全员可用）：按「使用过的服务器数」排行，附带样本数与平均在线人数；
  不传组名时汇总全部组。`history.top_maps()` 里必须过滤 `max_players>0` 与
  `map_name<>'无'`，否则离线记录的占位地图名「无」会永远排第一。
- `history.series()` 默认 `online_only=True`：离线那一刻记的 0 人不代表「没人玩」，
  不过滤会把曲线在掉线时拽到 0。

#### 服务器恢复提醒：查离线服后自动盯着，恢复了 @ 你

只做恢复，不做掉线告警——掉线告警会和收藏推送重复。登记是**被动**的：
只有有人真的在群里查了某台服、且那时它是离线的，才登记。

- `云5` / `connect host:port` 返回「服务器无响应」时写一条记录到
  `<data_dir>/watch.json`（新增 `consts.WATCH_FILENAME`，已加进
  `NON_GROUP_FILENAMES`，否则 registry 会把 `watch.json` 当成服务器组扫描）。
- 新增定时任务 `l4_watch_check`（`services/watch.py`，默认每 180 秒）：
  `a2s_info_batch_ordered(..., want_players=False)` 复查这批服，
  `max_players != 0` 即视为恢复，用 `MessageSegment.at(uid)` @ 当时查询的人，
  推完自动移除该条。
- **刻意不走 probe 快扫**：probe 用 `_probe_sem`（Semaphore 16），和用户的
  `/云` 共用，实测会把 `/云` 从 2.2s 拖到 8.4s；这个任务走另一套 `_sem`。
- 新增配置：`l4_watch_interval`（180，0=关闭）、`l4_watch_ttl`（86400，0=不过期）、
  `l4_watch_max`（200，0=不限）。同 `(服, 群, 用户)` 去重并刷新时间。

#### 帮助图同步

- `render/help/Help.json` 新增 `l4热力图` / `l4趋势` / `l4热门地图` 三项，
  均为整组维度、全员可用；`(组)(id)` 的说明补上「离线登记恢复提醒」
  （卡片宽约 250px，再长会溢出，所以用的是短句）。
- 「SourceBan服务」7 条 `need_admin` 由 `false` 改为 `true`（这些指令现在都要
  SUPERUSER）；顺带修正 `l4删除组` 的示例（原来错写成 `l4列组 云`）、
  给 `l4删除页` / `l4导出组` 补上缺失的示例参数。

#### 出图：背景图不再横向平铺 + fontconfig 自带、跨平台

- `normal.html` 的 body 背景从 `top left / auto 100% repeat-x` 改成
  `center top / cover no-repeat`。内置 `background.jpg` 是 1196×1920 的竖版图，
  按「页面高度等比缩放 + 水平平铺」会在宽页面上出现同一张图的 3 份拷贝；
  `cover` 是单张铺满（裁切不重复）。同时补 `background-color: #23232b` 兜底，
  避免页面比图片高时底部露白。
- 新增 `render/fonts/fonts.conf`（随包发布），由 `fontconfig_env.ensure_fontconfig_env()`
  在 import 阶段写进 `FONTCONFIG_FILE`。此前必须手工在 `.env` 里配一个绝对路径，
  Windows 与 Linux 各配一份、换机器就失效。现在两个平台零配置；用户自己设了
  `FONTCONFIG_FILE` 仍然优先。
- `fonts.conf` 同时列了 Linux 与 Windows 字体目录，`sans-serif` 的 prefer 列表
  补了 `Noto Sans CJK SC` / `Source Han Sans SC` / `WenQuanYi Micro Hei`，
  Linux 上不再依赖「雅黑恰好存在」。
- 修正 `tests/test_reload_paging.py` 里遗留的旧断言：htmlkit 的参数名是
  `image_format`（htmlrender 时代叫 `type`），迁移时漏改，导致该用例一直失败。

#### 查服提速 + 长图可读性

- 新增 `l4_render_cache_ttl`（默认 0）：以渲染出的 HTML 摘要为键缓存 JPEG，服务器状态没变的重复查询直接复用图片；配合 A2S 缓存可把短时间内的二次查询从约 1.1s 降到 0.02s。
- 新增 `l4_jpeg_quality`（默认 82，原为写死的 90），可调低以减小图片体积、加快上传。
- 建议的快而可读配置（已写入部署侧 `.env.dev`）：`L4_A2S_TIMEOUT=1.0`（实测 2.5/1.5/1.0/0.7s 均识别 53/67 在线，冷查询 2.6s→1.2s）、`L4_A2S_CACHE_TTL=30`、`L4_IMAGE_PAGE_SIZE=12`、`L4_PLAYERS=2`、`L4_RENDER_CACHE_TTL=30`。单张图从 902×2187 降到 902×966 / 902×786，避免 QQ 把长图压糊。
- 实测「云」组：首次 2.35s、缓存内 0.03s，两张图合计 249 KB（原单张 418 KB）。

#### 修复中英数混排字体不一致（大小 / 字重 / 基线对不上）

- 模板字体栈统一为 `'Microsoft YaHei', 'Segoe UI', sans-serif`：雅黑在前，汉字与西文、数字同出一套字形。原来把 `Segoe UI` 放在最前，西文和数字走 Segoe、汉字回退雅黑，x-height 不同，同一行里一大一小。
- `normal_old.html`（`l4_style=old`）此前**没有声明 `font-family`**，litehtml 默认给西文用衬线体、汉字逐字回退，问题最明显；已补上字体栈。
- `workshop.html` 从 `Arial, sans-serif` 改为雅黑优先；`.offline-id` 去掉 `Consolas`（编号是「云12」这类汉字+数字，等宽字体没有汉字，会再次拆成两套字形）。
- 文档补充 `fonts.conf` 的通用字族映射写法，并说明「没有 fonts.conf 时 `sans-serif` 会匹配到缺汉字覆盖的字体」这一根因。

#### 后台巡检可关闭：只在查服指令时请求

- `l4_history_interval` / `l4_favorite_check_interval` 的下限从 60 / 30 放宽到 **0**。设 0 时不再注册对应的 apscheduler 任务，插件不会自己定期发 A2S 请求，只有收到查服指令时才查。代价：`l4热力图` 没有数据，收藏的上下线 / 人数阈值 / 地图变化通知不再触发。
- 修复：收藏巡检不再用 `next_run_time=None` 注册。APScheduler 3.x 里这个参数表示「以暂停状态添加」，任务会永远不执行——此前 `l4_favorite_check` 实际从未跑过。

#### 出图改用 nonebot-plugin-htmlkit（litehtml），去掉 Playwright / Chromium

- 出图依赖从 `nonebot-plugin-htmlrender` + Chromium 换成 `nonebot-plugin-htmlkit`（litehtml，纯 C++ 本地渲染）：不用 `playwright install`，不留浏览器进程，Windows / Linux 都有预编译 wheel。`playwright`、`nonebot-plugin-htmlrender` 连同只服务于它的传递依赖（`pyee`、`greenlet`、`python-markdown-math`）已从 `pyproject.toml` / `uv.lock` / `requirements.txt` 移除。
- 同时去掉 `nonebot-plugin-localstore` 依赖（它原本是 htmlrender 0.6.x 强制 require 的）：数据目录一直由 `services/path_resolver.py` 直接拼 `<cwd>/data/nonebot_plugin_l4d2_server/`，没有走 localstore 的解析逻辑。`L4_USE_LOCALSTORE` / `L4_LOCALSTORE_SUBDIR` 这两个从未生效的配置项也从 README 移除。
- 模板按 litehtml 的能力重写：`display:grid` → 浮动三列（模板里 `batch(3)` 显式分行，卡片高矮不一时顺序也不会乱）、`display:flex` → 块级 / 行内块、状态开关的 `position:absolute` → 静态状态胶囊；`l4_style=old` 的模板同样重写。
- litehtml 不渲染 SVG：平台图标与 GitHub 图标改为同目录下 52px 的 PNG（`l/w/m/github.png`），页面上仍按 13px 显示。新增图标请一并提供 PNG。
- litehtml 不支持 `backdrop-filter`：背景图上的文字改用更高的白底不透明度压住（`.outer-frame` 0.72、`.server-card` 0.85）。
- 出图并发锁改为「同一时刻只出一张图」——litehtml 在 C 层同步渲染、占住 GIL，并发开图只会互相拖慢。
- 升级后可以卸载 `nonebot-plugin-htmlrender`、`playwright`，并删除 `~/.cache/ms-playwright`（约 300 MB）。

#### 关键词屏蔽（README「屏蔽与关键词」方案 4）

- 新增配置 `l4_block_keywords`（正则列表，不区分大小写）：服务器名命中则整台隐藏（组查询、`l4全服`、`l4查找`、`l4查人`、tj/zl/kl），单服 / `connect` 查询回「该服务器已被屏蔽」；玩家名命中只隐藏该玩家，人数仍按 A2S 上报，tj/zl/kl 的判断仍按真实玩家列表。
- 过滤逻辑在 `services/blocklist.py`，接在 A2S 结果和输出之间；非法正则记警告后跳过。收藏推送、历史记录不受影响。
- `connect` 查询改为复用单服查询逻辑（`get_ip_server` → `_render_single`）。
- 测试：`tests/test_a2s_cache.py` 加载模块时复用已加载的模块，测试文件之间不再依赖执行顺序。
- 敏感词库（打码，不隐藏）：命中的词在服务器名、玩家名里替换成 `*`，服务器和玩家照常显示。新增配置 `l4_block_builtin_words`（默认关闭），打开后加载包内 `block_words/`（[konsheng/Sensitive-lexicon](https://github.com/konsheng/Sensitive-lexicon) 的 8 个分类，约 2100 词，MIT，已删掉和 L4D2 用语、常见昵称冲突的词）；`<data_dir>/block_words/*.txt` 的自定义词表总会加载，`l4刷新` 重新读取。
- 词库匹配：逐字 NFKC + 小写后，中文按子串、纯字母数字按整词匹配，少于 2 个字的词不加载；5 万词加载约 30ms，500 个名字匹配约 10ms。不在线服的占位名「服务器无响应」不打码。

#### 组查询默认只看有人的服务器 + `云全` + 去掉 `Anne云服#N` 前缀

- `云`（任意组名）默认只列有人的服务器，标题显示「有人的服务器 N 台（在线 x/y 台）」并提示发送 `云全` 查看全部；一台有人的都没有时回一句文字提示，不出空图。
- `云全`（组名 + 「全」）列出全部在线服（含没人的），不在线列表放最后一页；两种模式都按 `l4_image_page_size` 拆成多张图，文字模式（`l4图片 关闭`）同样过滤。
- 列表里的服务器名去掉 `l4_name_strip_pattern` 匹配的前缀（默认 `^Anne云服#\d+`，只匹配 Anne 云服，其他服务器名不受影响）：`Anne云服#57[普通药役][8特20秒]` 显示为 `云57:[普通药役][8特20秒]`；只有前缀的名字保留原样；单服卡片（`云57`）仍显示完整服务器名。
- `l4_image_max_servers` 改为按本次要显示的服务器数判断。
- `tj` 从服务器名的任意一个方括号里解析「N特」：此前只看第一个方括号，`Anne云服#57[普通药役][缺人][无MOD][8特20秒]` 解析失败，`tj` 永远找不到服。

#### 大组分页出图 + 出图兜底 + 刷新指令即时生效

- 组查询（`/云` 等）按 `l4_image_page_size`（默认 30）把在线服分成多张图逐条发送，标题带「第 N/M 页」，不在线列表放最后一页。原来一张图装全组：100 台约 7500px 高，超过 16384px（约 230 台）后 Chromium 截图直接丢内容。
- 出图改 JPEG（体积约为 PNG 的 1/3），同一时刻只开一个 Chromium 页面；浏览器崩溃重试一次，超时不重试；失败的页及同次查询后续各页改用纯 PIL 简易图，不再回复误导性的「服务器无响应」。
- 背景图直接以 `file://` 引用原文件，不再复制进包目录（插件装在只读位置时会导致每次出图失败）。
- `l4图片 关闭` 现在对组查询 / 单服查询都生效（此前被忽略；文字模式下的组查询原本会输出 Python 对象）。
- `l4查看组` / `l4列组` / `l4导出组` / `l4导出全部组` / `l4全服` 超长时按 2000 字一条切分发送；导出 JSON 一台服一行，多条拼起来仍是合法 JSON。
- 刷新指令即时刷新内存：
  - `registry.load_all` 建好新表后一次性替换并加锁，重载途中的查询不会拿到空组；`anne` 等别名重载后不再丢失（此前 l4reload / l4reloadsb 之后 `anne` 失效）。
  - `l4reloadsb` 全部组写完盘后只重载一次；重载时清空 A2S 缓存；SourceBans 抓到 0 台时报错并保留原列表（此前会把整组写空）。
  - `l4删除组` 同步移出内存；运行中新增「云」组后 tj / zl / kl 立即可用。
  - `<组名>.json` 优先于其它文件里的同名组；`favorites.json` / `notify_state.json` 等不再被当成服务器组（此前 `host:port` 会被注册成指令）。
- A2S 缓存：`want_players=False` 的结果不再冒充「没人」给要玩家列表的查询；缓存存独立拷贝，出图改写玩家名不再污染缓存（TTL 内二次查询时长后缀重复）。
- 新增配置 `l4_image_page_size`（1~200，默认 30）。

### 1.4.1

#### A2S 历史 + 跨服模糊查人 + 收藏阈值/Wipe 推送

借鉴 `rust-stats` / `7dtd-watch` / `SzDiscordBot` / `left-for-bot` / `kitasoda_server_bot` 的设计，一次提供三个能力。

- 新增 `services/history.py`（SQLite，Python 3.12+ 自带 `sqlite3`，零新依赖）：
  - `record()` 落 `<data_dir>/history.db`，主键 `(host, port, timestamp)`。
  - `heatmap(host, port, days=7)` 返回 `[(weekday, hour, avg, sample_count)]`；样本 < 3 的格子 `avg` 置 0 避免误导。
  - `detect_wipe(host, port, current_map)` 与上次记录的 `map_name` 对比，变化时返回 `"old → new"`，配合收藏推送给订阅者。
  - `purge_older_than(days)` 启动时清过期记录。
- 新增 `commands/history.py`：
  - `l4热力图 <组> <id或ip> [天数]` — 输出 7×24 ASCII 条形热力图。
- 新增 `commands/fuzzy_search.py`：
  - `l4查人 <玩家名>` — 跨所有组并发查 A2S，用 `difflib` 模糊匹配（容忍空格 / 全角符号 / tag），命中 ≤ 4 直接列，> 4 给精简菜单。
- `services/favorite.py` `run_favorite_check` 升级：
  - 每条 A2S 结果顺带 `history.record()`。
  - **Wipe / 章节切换检测**：`map_name` 与 `notify_state[host:port].last_map` 不一致时推 `🔄 标签N 名称 地图变化 old → new`。
  - **阈值智能通知**：每条 favorite 可独立挂 `thresholds: [int]`，向上跨过阈值才推 `📈 标签N 名称 已达 N 人`，掉回去后再次跨过才重推（避免横跳刷屏）；`notify_state` 加 `last_map` + `fired_thresholds` 字段。
- `__init__.py` `_on_startup` 注册 apscheduler interval 任务 `l4_history_record`（周期 `config.l4_history_interval`，默认 300s），覆盖未被收藏的服；启动时 `purge_older_than(config.l4_history_retention_days)`。
- 新增 config：
  - `l4_history_interval`（int, ge=60, default 300）。
  - `l4_history_retention_days`（int, ge=1, default 30）。

### 1.4.0

#### 数据路径

- 数据根目录固定为 `nonebot_plugin_localstore` 管理的目录（`<cwd>/data/nonebot_plugin_l4d2_server/`），不再支持 `l4_path` / `l4_use_localstore` 自定义。
- 首次启动时若 localstore 空、且插件根自带 `data/L4D2/` 有内容，会自动迁移过去（`services/path_resolver.migrate_legacy`）。原插件根 `data/L4D2/` 保留供用户手动确认后删除。

#### 性能

- A2S 批量查询并发：**默认不限**（`l4_a2s_concurrency=0`，等同于旧版 `asyncio.gather`）。如需在轻量服务器上加节流，把 `.env` 的 `L4_A2S_CONCURRENCY=N` 设成 `>0` 即可。
- **整组查询快扫**（`/云`、`/云全`、以及 `tj`/`zl`/`kl` 筛选）：先从 5.7-7.7 秒降到 2.2-2.6 秒。做法有四条：
  1. 首轮用 `l4_a2s_probe_timeout=1.0s` 短超时扫全部（在线服 `ainfo` 实测 p90 < 70ms）；
  2. `l4_a2s_probe_passes=2` 轮，第二轮只重试失败的服 —— 单轮会漏 1-8 台，两轮既准又快；
  3. 探测走独立的 `l4_a2s_probe_concurrency=16` 信号量（实测 8 并发 4.2s、16 并发 2.2s、24 以上开始丢包）；
  4. `l4_a2s_negative_ttl=60s` 负缓存记住死服，窗口内直接跳过（同一 bot 反复被 `/云` 时 2.2s → 0.01s）。
  离线结果只写负缓存，不占 `l4_a2s_cache_ttl`。`l4_a2s_probe_timeout=0` 可退回旧的一次性行为。
- **玩家列表只在探测后查，且只对有人的服查**（`player_count > 0`）：空服不再白跑一次 `aplayers`。
- **`tj`/`zl`/`kl` 筛选改为整组一次批量查询**：原先逐服串行 `await`，67 台组里有死服时每台都要等满超时（最坏几分钟）；现在同样 2.2 秒。
- **历史巡检默认改为 1 小时一次**（`l4_history_interval=3600`，原 300 秒）：服务器状态以小时为粒度变化，5 分钟采样只是给热力图堆样本。
- **历史巡检对离线服指数退避**（`l4_history_dead_retry_max=7200`）：实测 103 台里 48 台从来没上线过，原先每 5 分钟都要为它们白等满 2.5 秒超时。改成连续离线按 `1h→2h` 退避封顶 2 小时，稳定后单轮只查在线过的服（55 台约 2.6 秒），负缓存命中时降到 0.12 秒。退避只影响历史采样，用户主动 `/云` 不受影响。
- **热服加密采样**（`l4_history_hot_interval=300` / `l4_history_hot_window=7200`，新增 `services/history_hot.py`）：主巡检周期拉到 1 小时后，热力图一个格子只剩 1 个样本，够不到 `heatmap()` 的"≥3 样本"下限。为此另挂一个 5 分钟任务，只挑 2 小时内出现过玩家的服补采样（实测个位数到二十几台，单轮 0.1-0.5 秒、热缓存 31ms），没人玩的服自然掉出名单。与主巡检一致不走 probe，避免抢 `/云` 的 `_probe_sem`。两项任一设为 0 即关闭。
- A2S 结果按 `(host, port)` TTL 缓存 15 秒（`l4_a2s_cache_ttl`），命中返回 `deepcopy` 防下游 mutate 污染。
- A2S 单服超时 `l4_a2s_timeout=2.5s`（旧版硬编码 3s）。
- 图片渲染加 `asyncio.wait_for(timeout=l4_render_timeout=15)` 硬上限：超过时间 / 异常 / 空字节一律返回 `None`，上层自动 fallback 到纯文字汇总，避免 OneBot WS 心跳丢失后被踢。
- SourceBans 整组刷新 `refresh_all_pages` 改成 `asyncio.Semaphore + gather`，复用 A2S 并发上限。
- 创意工坊批量 `download_many` 用 `Semaphore + gather`（默认 3，`l4_workshop_concurrency`）；新增 `http_helpers.stream_download`（1MB 流式 + total=3600 / connect=30 / sock_read=60 超时），大文件不再 `await resp.read()` 全缓冲。

#### 收藏 / 订阅

- 新增 `services/favorite.py`：每组收藏 `{tag, server_id, host, port, target_group_id, server_name_snapshot, created_at}`，存在 `<data_dir>/favorites.json`；通知状态 `{host:port: {online, player_count, last_check_at, last_alert_at}}` 在 `notify_state.json`。
- 通过 `nonebot_plugin_apscheduler` 注册 interval 任务（`l4_favorite_check_interval=300`），比对 `|Δplayer_count| ≥ l4_favorite_player_delta` 才推，按 `target_group_id` 分群推送避免重复。
- 新指令：`l4收藏 <组> <id>` / `l4取关 <组> <id>` / `l4收藏列表` / `l4通知目标 <组> <id> <群号>` (SUPERUSER)。

#### 单服 CRUD

- 新增 `store/groups.py` 四个异步函数：`add_server` / `remove_server` / `update_server` / `list_servers`。`tag` 不存在时自动建空组。
- `registry._normalize_server_entry` 不再强制重编号 1..N，保留已有 `id`（避免 `云1` 这类后缀指令断号），新增条目按 `max(existing_ids) + 1` 续号。
- `ServerRegistry` 增加 `add_server` / `remove_server` / `update_server` / `get_server` 内存接口，底层走 `store/groups.py` 持久化再回灌 `load_all`。
- 新指令（SUPERUSER）：`l4添加服务器 <组> host:port` / `l4删除服务器 <组> <id或ip>` / `l4修改服务器 <组> <id> <新ip>` / `l4查看组 <组>`。

#### 错误体系

- 新增 `services/errors.py`：`L4Error` 基类 + `L4ServerUnreachableError` / `L4TimeoutError` / `L4InvalidInputError` / `L4NotFoundError` / `L4HTTPError(status=)`。handler 统一 `except L4Error as e: await UniMessage.text(str(e)).finish()`，渐进式替换。

#### 渲染

- 不在线服务器在图片底部以「不在线 (N 台)：云22, 云25, …」文字区块展示，替代原来的红色 🟢 卡片占位。
- `registry._iter_server_files` 跳过空文件（size == 0），容错 `data_dir` 不存在（首次启动前）。

#### 文档 / 黑名单

- README 「屏蔽与关键词 — 实现思路」章节记录四类方案（SourceBans 自动同步 / 本地 JSON 黑名单 / SourceMod HTTP 镜像 / 关键词正则），本期未实现代码。

### 1.x.x (重构)

- 移除未使用的直接依赖 `rcon` 与 `rarfile`（rar 解压由 `pyunpack`/`patool` 调用系统 `unrar`/`7z` 处理）
- 服务器组存储扁平化：`data/L4D2/l4d2/<tag>.json` → `data/L4D2/<tag>.json`
  - 旧版布局会在启动时自动迁移；旧单文件 `l4d2.json` 在被识别为服务器数据时会拆分为对应组并重命名为 `.bak` 备份
  - 仍保留对旧版 `l4d2/` 子目录与旧版 `l4d2.json` URL 映射的向后兼容读取

### 1.0.0a1

- 基础服务器查询+图片显示
- connect指令访问服务器
