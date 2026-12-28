# 同款和关联

`assethub search --same-style 222 --frame 1 --product-index 1 --color 黑色 --json`，商品编号按该帧从 1 开始。返回 select_product 时向用户确认对象。换色保留目标颜色，正背面用 --angle，细节可用 --purpose 细节展示 --detail 拉链，局部镜头不要自行加整件品类。不要同时传其他参考图。需要同款其他配色时不要按 style 排除。
只有可信来源且对象标识匹配才确认关系。来源提示、文字或结构相近、向量相似均不能单独证明同款。明确要求已登记关系时加 --mode registered；group 仅查看已有线索。按 relation_evidence、missing 和服务端分组说明结果。
