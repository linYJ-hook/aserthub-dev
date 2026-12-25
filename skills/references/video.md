## 视频预览

- 搜视频先用 `assethub search --type video --board --limit 6 --json` 叠加镜头条件，一次取回带编号、帧号、秒数的 JPEG。用图像工具看返回的 path。每页最多 8 份，每段最多 4 个命中帧，翻页用 --offset，cover 只表示封面。无命中时返回 JSON。普通 search 默认精简结果，需要完整标签、matched_products 或关联属性时加 --full。
- `assethub preview 234 --json` 看单段全部采样帧。加 --frame 2 取第 2 帧缩略图，加 --at 6.5 看 6.5 秒截图，加 --cover 仅取封面，三者互斥。采样可能漏掉短镜头，按需在相邻时间点补看。预览失败时说明缺口。选材时禁止为抽帧下载原片或读取共享原件。
- `assethub group 190 --json` 按全景、细节、开箱等查看预建关联。strict 为结构和来源都符合的同款候选，candidates 仅有来源线索，可能不同款，indexed 为 false 时用 --related 和 --same-style 分别查。不得将候选当作已确认 SKU。


视频只有一个采样点时，用 assethub preview 169 --at 2.5 --json 等命令补取可用画面，失败时说明。采样点不等于镜头区间，不能据此承诺连续时长。

## 包装状态与品牌检索

- 用 `assethub search --packaging 已装箱 --json` 找已装箱成果，--packaging 还支持闭合、已打开、拆封中、无包装。API 同名参数 packaging。新字段仅在有证据时出现。
- --intent 拆封、开盒、取出商品可分别查询。一个采样点可含多种连续动作，交付前检查附近画面。品牌按可见标识筛选，Alo Yoga、TNF 等会归一。标签缺失时可用参考图片查候选并核实标识，不能凭包装推断商品品牌。


## 实况照片、开箱与品牌

- 用 `assethub search --live-photo photo --json` 找配对静态图，motion 找动态片段，paired 找两者。get 返回 live_photo.peer，`assethub search --live-pair 229 --json` 只找另一份。只按可见的唯一 Apple 标识配对。实况条件仅用于精确搜索，交付时避免重复选两份。
- `assethub search --type video --purpose 开箱 --clip-brand LV --json` 查同一视频出现过品牌的开箱帧。--intent 可精确选拆封、开盒、取出商品、包装展示、商品展示、空镜等。镜头用途取自采样帧，交付前复核预览。
- --brand 匹配当前帧任一品牌。--packaging-brand 只匹配包装，--product-brand 只匹配商品。支持 LV、Louis Vuitton、Converse。全片或包装品牌不能证明商品品牌及真伪。API 查询参数将连字符改为下划线。
