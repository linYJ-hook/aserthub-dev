# 视频

`assethub search --type video --shot 全身 --action 行走 --json` 返回命中帧。seconds 为采样点，不能推断连续镜头区间。使用 --full 获取完整帧。需要单帧预览时用 `assethub preview 190 --frame 1 --json`。同款镜头按 same-style.md，未确认的来源线索不得当作 SKU。

## 实况照片、开箱与品牌

- 用 `assethub search --live-photo photo --json` 找配对静态图，motion 找动态片段，paired 找两者。get 返回 live_photo.peer，`assethub search --live-pair 229 --json` 只找另一份。只按可见的唯一 Apple 标识配对。实况条件仅用于精确搜索，交付时避免重复选两份。
- `assethub search --type video --purpose 开箱 --clip-brand LV --json` 查同一视频出现过品牌的开箱帧。--intent 可精确选拆封、开盒、取出商品、包装展示、商品展示、空镜等。镜头用途取自采样帧，交付时附上采样秒数。
- --brand 匹配当前帧任一品牌。--packaging-brand 只匹配包装，--product-brand 只匹配商品。支持 LV、Louis Vuitton、Converse。全片或包装品牌不能证明商品品牌及真伪。API 查询参数将连字符改为下划线。
