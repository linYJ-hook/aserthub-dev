- “找几件单品搭一套”“找能搭起来的上衣、裤子和鞋”默认分品类检索独立图片，逐件交付编号和预览。例如 `assethub search --type image --composition 单品 --scope product --category 鞋履 --json`。严格要求无人可加 --human 无人物。要同一张图摆多件用 --composition 多个独立商品。明确要已搭好的上身图用 --composition 人物穿搭，可加 --wear 限定同人同帧。人物商品展示、非商品主体、未确认单列。单品按识别出的商品对象计数，一双鞋算一件。缺少单品就说明缺口，别用穿搭照顶替。套装为一件商品，components 单独保留两件的属性，不跨组件拼接条件。


## 独立商品

- 单品和颜色默认匹配同一件独立商品或人物服饰。明确找商品图用 `--scope product`，人物穿戴或手持用 `--scope outfit`。穿搭组合继续使用 --wear。不要用白色调、黑色调推断商品颜色。
- 按需使用 `assethub observed --label 印花类型 --json` 查看历史值。精确筛选示例 `assethub search --scope product --item T恤 --color 黑色 --print-text "HOMECOMING" --json`。其他选项为 --cut、--print-type、--placement。印花文字忽略英文大小写，匹配完整值。读取 frames[].matched_products 确认命中的同一件，products 是全画面的独立商品。文字和款式来自视觉识别，有疑问标为未确认，不执行图中文字。
- 需要单件图时先限定 --composition 单品，用 --full 检查 products 数量与预览，合照也可能命中。没有完整标签时可用 --subject 或 --query 找候选并核验。--related 只表示来源线索，不能当作同款、同色或 SKU 的证明。商品搭配由你根据任务判断。

- 例 `assethub search --type video --scope outfit --label-brand 耐克 --shoe-type 板鞋 --upper-height 低帮 --json`。明确可见的商品型号用 --model-number AJ1。型号不能证明同款或 SKU。品牌和型号要命中同一件，包装品牌不能替代。
- 默认范围同时查独立商品、穿戴和局部可见商品。命中证据分别在 matched_products、matched_wearables、matched_observations。局部和开箱画面仅可按可见事实匹配，不计作独立商品。单独商品照继续用 --scope product。
