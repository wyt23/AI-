# AI 自动化文献综述系统

这是一个项目化的自动化综述生成与展示系统。项目会根据每个综述项目的主题和检索范围从 arXiv 抓取论文，调用大模型提取 11 个结构化字段，再生成趋势图、方法对比表、研究空白和综述报告，最后通过 Streamlit 中文 SaaS 后台展示。

## 本地启动

### Windows 推荐方式

双击 `run.bat`，脚本会自动创建 `.venv`、安装依赖并启动页面。

也可以在 PowerShell 里手动执行：

```powershell
cd C:\Users\你的用户名\Desktop\AI-Auto-Survey-main
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe database\db_manager.py --config projects\rag-llm\project.yaml
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

如果电脑没有 `py` 命令，把第二行改成：

```powershell
python -m venv .venv
```

### macOS / Linux

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python database/db_manager.py --config projects/rag-llm/project.yaml
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

打开 `http://127.0.0.1:8501` 即可查看页面。

项目已内置默认演示项目 `projects/rag-llm/`，解压后无需联网即可查看 141 篇论文、图表和完整综述。

如果出现 `streamlit: The term 'streamlit' is not recognized`，说明当前终端没有找到 Streamlit 的命令入口。请使用上面的 `python -m streamlit run ...` 写法，或先激活 `.venv` 后再运行。

## DeepSeek 配置

前端侧边栏的“控制台设置”提供 DeepSeek API Key 密码输入框，密钥只保存在当前会话中，不会写入本地文件或 git。

如果需要命令行运行完整流水线，可以复制 `.env.example` 为 `.env` 并填写：

```bash
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
```

`.env` 已被 `.gitignore` 忽略，请不要提交真实密钥。

## 演示建议

1. 先看左侧项目卡片，默认项目 `rag-llm` 会自动加载。
2. 在“概览”页查看论文数、当前抓取范围、趋势图；“数据处理详情”里可以刷新本地展示。
3. 进入“文献库”，用标题搜索、置信度滑条和研究方向标签查看单篇论文的 11 个字段。
4. 进入“技术分析”，展示分类体系、趋势图和可搜索的对比表。
5. 进入“情报简报”，展示系统自动提炼的研究空白和未来方向。
6. 进入“完整综述”，查看当前项目的 `review.md` 正文。

页面标题右侧的“自动搜索并生成综述”会联网抓取 arXiv 并调用 DeepSeek；未填写 API Key 时不会启动真实更新。
