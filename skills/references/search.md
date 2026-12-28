# 搜索与分页

用 `assethub tags summary --json` 获取字段，`assethub categories --q 衬衫 --json` 查询分类，按需用 attributes --category-gid GID 或 observed --label 风格 查询，--cursor 接续分页。历史值仅供参考。未分类商品仍可按已有事实或语义找回。
```powershell
assethub search --type image --item 牛仔裤 --color 蓝色 --fit 阔腿 --prefer style=休闲 --limit 5 --json
assethub search --type video --wear "item=衬衫,color=白色" --wear "item=牛仔裤,color=蓝色" --shot 全身 --json
```
分类用 --category-gid，可选 --descendants。--attributes 属性GID=值GID 可重复。同一对象约束在后端校验。--strict 隐藏参考组。仅指定编号用 get，明确只查精确条件才用 --mode exact，已登记同款才用 --mode registered。单纯浏览不会触发编码。

保持原参数，使用 next_cursor 作为 --cursor 取下一页，游标失效后重新查询。不要按 total 推断确认数量。--exclude 接受最多 100 个逗号分隔编号，--distinct file、product、style 控制去重，缺可信标识时保留独立文件。切换条件或排除列表时清空游标。--full 返回完整命中帧与依据。明确要原件时按 delivery.md 交付。
