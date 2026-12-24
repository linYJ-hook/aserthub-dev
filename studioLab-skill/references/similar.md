## 外部参考图

用户要求用本地参考图片检索时，使用 `assethub search --image "./参考鞋子.jpg" --json`。可叠加精确条件，例如 `assethub search --image "./参考鞋子.jpg" --type image --subject 运动鞋 --angle 侧面 --limit 5 --json`。JPEG、PNG、WebP 上限 16 MiB。路径只交给本地 CLI，文件以二进制提交到本机 API。查询不入库。未命中缓存时，最长边 768px 的去元数据预览会发给北京百炼并按量计费。只使用用户允许发往百炼的参考图，权限不明确先询问。cache_hit 为 true 表示复用图像向量，null 表示无候选，跳过模型。外部图可能命中完全相同的库内图。已有库内 ID 优先使用 --similar。


## 语义检索、以图搜图和混合检索

- `assethub search --semantic "运动鞋旁有玩偶，侧面特写" --json` 使用百炼对查询文字生成向量，未缓存文本会发送到北京百炼并计费。不要提交密钥、个人信息、私有路径。
- `assethub search --similar 161 --json` 使用可访问的库内素材为参考，默认第一帧，视频可加 `--frame 2`。结果排除参考素材自身。无需上传原件，不能把相似图当成已确认的同款。
- `assethub search --semantic "包装盒旁的鞋子" --type image --subject 运动鞋 --angle 俯拍 --json` 先按标签精确限定，再按相似度排序。商品独立展示用 --subject；人物穿戴用 --item 和 --wear。--semantic、--similar、--image 三选一，均可组合精确过滤。--query 仍为关键词硬条件。
- 标签精确筛选后只按 visual 图像向量的余弦相似度 score 由高到低返回，视频按命中帧最高分排序。分数不代表概率。unindexed 为 null 时未统计尚未建立向量的素材，可用普通精确搜索核对。用 `assethub vector 161 --json` 查看索引状态。参考图未就绪时不要擅自改用其他参考图。
