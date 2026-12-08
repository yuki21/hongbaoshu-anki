# 2027 红宝书考研词汇 Anki 词书生成器

将扫描版《2027 红宝书考研英语词汇》PDF 自动解析、OCR 识别、牛津音标校对、拼写清洗、语音合成并打包为支持 macOS 深浅色模式的 Anki `.apkg` 记忆卡包。

## 词库规模
- **必考词（Unit 01 – Unit 26）**：1,847 词
- **基础词（Unit 01 – Unit 31）**：3,139 词
- **总计**：4,986 词（按 `Unit` 切分 57 个子牌组）

## Releases 下载（推荐直接使用）
请在仓库右侧 **Releases** 中直接下载成品 `.apkg` 双击导入 Anki：
- `红宝书_必考词.apkg` — 仅包含必考词 Unit 01–26（1,847 词 + 发音）
- `红宝书_基础词.apkg` — 仅包含基础词 Unit 01–31（3,139 词 + 发音）
- `vocabulary.apkg` — 必考词 + 基础词完整合集（57 个子牌组）

## 卡片特性
- **双栏流式拼接**：跳过每单元顶部的「本单元词汇预览」勾选框，按左栏 → 右栏 → 跨页顺序拼合词条，并分离 `辨析` / `关联词汇` / `表示态度的词` 方框内容到 `Notes` 字段。
- **牛津标准音标**：优先通过 macOS `CoreServices`（牛津词典 `BrE`/`AmE`）补全音标，`eng-to-ipa` 兜底，过滤中文词典与乱码音标。
- **OCR 纠错与 HTML 排版**：英文拼写校验、汉字形近字替换、`\n` 转换为 `<br>`。
- **语音合成**：使用 `edge-tts`（`en-US-JennyNeural`）为全部词条生成发音 MP3。
- **现代卡片样式**：同时适配 macOS 系统深色模式与 Anki `.nightMode`，`【助记】` 独立高亮展示，例句弱化排版。

## 文件说明
- `ocr_helper.swift` — macOS 原生 Vision OCR 并发批处理与系统词典音标查表工具
- `render_all.py` — PyMuPDF 双栏裁剪、单元起始/结束线自动检测与 300 DPI 渲染
- `clean_ocr.py` — 中英文 OCR 纠错、词头修复、波浪号规整与 `<br>` 格式化
- `parse_and_clean.py` — 全书流式解析、音标匹配与清洗导出 `vocabulary_full.json`
- `generate_audio.py` — `edge-tts` 异步并发 MP3 语音合成
- `build_apkg.py` — `genanki` 模板、CSS 样式与分模块 `.apkg` 打包
- `test_page_parse.py` / `test_page9_output.json` — 单页裁剪解析测试脚本与样例输出
- `vocabulary_full.json` — 全量清洗后的结构化词库 JSON

## 本地复现环境（macOS）
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
swiftc -O ocr_helper.swift -o .cache/ocr_helper

python render_all.py
./.cache/ocr_helper ocr-batch .cache/ocr_manifest.json .cache/ocr 6
python parse_and_clean.py --pass1
./.cache/ocr_helper ipa-file .cache/all_words.txt .cache/all_ipa.json
python parse_and_clean.py --pass2
python generate_audio.py
python build_apkg.py
```
