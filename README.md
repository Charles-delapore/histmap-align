# histmap-align (0.1.0)

> **合成数据与许可声明**：
> 1. 本仓库全程采用 **MIT License** 宽松开源协议。**未复制、改写或引入 `knowledge-computing/mapkurator-system`（CC BY-NC 2.0）、`allmaps/allmaps` 或 `code4history/Maplat` 的任何源代码、模型权重或数据**；Allmaps 与 Maplat 仅作为功能架构参考（依据仓库根目录所附离线摘要 `spec-allmaps-iiif.md` 与 `spec-maplat.md`）。
> 2. `fixtures/` 与 `examples/` 中的全部古图图像、控制点、注记、异体字表、地名表与政区多边形**均为合成数据，仅用于演示与测试管线，不代表任何真实历史地点、人物或史料**。

## 四步三维对齐管线

1. **Allmaps IIIF 配准解析 (`histmap_align.iiif`)**：读取 Georeference Annotation 中的 GCP（像素 `resource` ↔ 经纬度 `target`），支持 `helmert`（4 参数相似变换）、`polynomial`（1 阶仿射 / 2 阶多项式）与 `thinPlateSpline`（薄板样条），计算像素等价残差 RMS 并在超过阈值（默认 5.0 像素）时发出警告。
2. **Maplat 风格同胚非线性双向映射 (`histmap_align.homeomorphic`)**：基于 Delaunay 三角剖分 + 三角形内重心坐标插值，实现正向（古图像素 → 现代经纬度）与反向（现代经纬度 → 古图像素）双向映射；自动检测翻转/退化三角形并报错列出涉及控制点；凸包外点默认标记为 `extrapolated=True`（或按配置 `reject` 拒绝）。
   - **与全局刚性/多项式变换的区别**：全局刚性或多项式重投影会强行“拉直”整幅古图，破坏明清方志舆图/山水意象古图的局部比例；分片线性同胚映射仅在局部三角形内平滑过渡，不撕裂、不折叠，局部比例畸变有界，保留古图艺术风貌。
3. **注记提取接口与合成解析 (`histmap_align.annotation`)**：定义注记记录结构，提供合成 CSV 解析器与外部 OCR 三元组 `(text, bbox, confidence)` 接入接口。**本包不内置 OCR 模型**。
4. **古今地名对齐与政区归属 (`histmap_align.gazetteer` + `histmap_align.pipeline`)**：支持精确匹配与异体字归一化匹配（最小合成异体字表）、模糊纪年区间（重叠/包含运算）、未匹配地名原样保留为 `"未匹配"` 不丢弃、合成 CHGIS 政区多边形按年份归属查询，以及 WHG URL/ID 字段透传占位。

## 运行端到端合成演示

```bash
PYTHONPATH=src python3 examples/demo_align.py
# 如需导出 GeoJSON 文件：
PYTHONPATH=src python3 examples/demo_align.py --output /tmp/aligned.geojson
```

## 未核验与降级项

- **Allmaps IIIF 字段规范**：未核验（以 `spec-allmaps-iiif.md` 摘要为准，精确 JSON-LD `@context` 与字段嵌套待对照 allmaps.org 官方文档）。
- **Maplat 官方算法细节**：未核验（以 `spec-maplat.md` 摘要为准，官方算法与凸包外处理规则待对照官方实现）。
- **GeoTIFF 读写 (`rasterio`)**：未核验（当前环境缺失 `rasterio`，古图读取降级为 PNG + Pillow/NumPy）。
- **OCR 模型与在线 CHGIS/WHG 服务**：不在本包离线验收范围；WHG 仅透传 ID/URL 占位。

## 许可证

MIT License，详见 [LICENSE](LICENSE)。
