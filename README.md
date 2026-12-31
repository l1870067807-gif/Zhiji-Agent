# 知机 · Zhiji Agent

运行在 Windows 上的本地电脑助手。它可以读取硬件配置，按需采样性能，结合预算规划升级，也可以用本地视觉模型识别报错截图。遇到卡顿时，模型根据上一步读数选择下一项只读检查；涉及系统修改时，程序要求用户在本机单独确认。

![知机工作台](zhiji/工作台预览.png)

## 从一个问题读源码

用户输入「电脑现在很卡」后，[工作台](zhiji/console_ui.py) 通过 [本地客户端](zhiji/agent_client.py) 请求 [网关](rag/gateway.py)。

1. [ReAct 调度器](zhiji/react.py) 向本地千问提供实时负载、系统事件、存储和电源四个候选工具。每次执行一项，最多三项。
2. [调用校验器](zhiji/function_calling.py) 检查名称、参数和调用数量。已调用的工具从候选列表移除，执行结果以 tool_call_id 关联到原请求。
3. 诊断中不开放写操作。若要切换电源计划或释放知机闲置模型，用户需单独申请并通过[本机确认](zhiji/repairs.py)。[效果验证](zhiji/reflection.py) 比较操作前后的负载和可用内存，用户可另行记录实际体验。

其他入口包括[升级顾问](zhiji/advisor.py)、[截图诊断](zhiji/vision_diagnosis.py)、[文档检索](rag/local_kb.py)、[本机记忆](zhiji/pc_memory.py)和 [MCP 服务](zhiji/mcp_server.py)。

## 快速开始

源码版面向 Windows 和 Python 3.12。以下 PowerShell 命令在仓库根目录运行。建议使用新建的虚拟环境。先运行无需大模型的测试和演示。

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -I -B -X utf8 -m unittest discover -s zhiji -p "test*.py"
& $py -I -B -X utf8 rag/test_kb.py
& $py -I -B -X utf8 zhiji/replay_reflection.py
& $py -I -B -X utf8 zhiji/start_zhiji.py
```

启动工作台后先试「本机配置」「性能体检」「修复验证演示」。不包含外部桌宠工程。可选的 pet.gpu_monitor 未安装时，部分 GPU 和磁盘繁忙率读数显示缺失。硬件和事件采集结果取决于 Windows 权限、驱动和设备支持。

## 启用模型功能

此仓库不分发模型、推理引擎和第三方二进制文件。模型推理需要另行准备兼容的 llama.cpp Windows Vulkan 运行时及相应依赖。按 [pet_bridge.py](pet_bridge.py) 的路径放置文件，使用前自行核对各组件许可。

```text
runtime/llama-server.exe
models/unsloth/Qwen3-4B-Instruct-2507-GGUF/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
models/unsloth/Qwen3-VL-4B-Instruct-GGUF/Qwen3-VL-4B-Instruct-Q4_K_M.gguf
models/unsloth/Qwen3-VL-4B-Instruct-GGUF/mmproj-F16.gguf
```

当前引擎参数选择 Vulkan0，支持的命令行选项取决于运行时构建。无兼容运行时时，生成式问答、模型选工具和视觉识别不可用。桌宠与工作台共用本地端口 18183、18184、18185，运行不同副本前请先检查端口占用。

检索默认可使用关键词。将资料放进根目录的「知识库」文件夹。可选的向量检索需要 numpy、onnxruntime、tokenizers 及配套 512 维编码器文件 rag/bge/model_quantized.onnx、rag/bge/tokenizer.json。仓库内 zhiji/refs/知识库 是项目自带的示例硬件资料。

## 可选的 MCP 服务

使用独立的标准输入输出进程提供六个只读工具，覆盖配置、性能、电源、存储、系统事件和升级估算。客户端配置见 [示例](zhiji/mcp-config.example.json)，将两个占位符替换为仓库的绝对路径。

```powershell
& $py -m pip install --target runtime/zhiji-mcp -r zhiji/requirements-mcp.txt
& $py -I -B -X utf8 zhiji/check_mcp.py
```

## 数据和使用边界

- 仅供可信本机环境，勿将本地接口暴露到公网。连接外部 MCP 客户端时，工具结果可能由客户端转交其模型服务。
- 本地记忆、操作审计和撤销点写入 zhiji/state。请勿提交个人文档、日志、数据库、模型权重或包含个人信息的截图。
- 价格是本地估算示例。硬件兼容性需要复核，短时负载和日志不能确诊硬件损坏。
- 公开版的检索测试使用临时样例文档。测试通过只代表覆盖场景满足预期。详见[使用指南](知机使用指南.md)。
