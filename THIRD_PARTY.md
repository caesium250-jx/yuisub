# 第三方组件

YuiSub 源码包含代码、字体和依赖清单。Windows 免安装包还包含 Python 运行环境、Qt、FFmpeg 和下列依赖。组件版权和许可证归各自的权利人所有。可查阅 [1.1 依赖版本](https://github.com/caesium250-jx/yuisub/blob/v1.1/requirements.txt) 和 [构建脚本](https://github.com/caesium250-jx/yuisub/blob/v1.1/tools/build_portable.py)。

| 组件 | 用途 | 上游项目与许可信息 |
| --- | --- | --- |
| Python 3.12 | 运行环境 | [Python 软件基金会](https://docs.python.org/3.12/license.html) |
| PySide6、Shiboken6、Qt | 桌面界面和媒体播放 | [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) · [Qt 开源许可](https://www.qt.io/development/open-source-lgpl-obligations) |
| NumPy | 波形和帧时间戳计算 | [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) |
| PyAV | 媒体解析 | [PyAV](https://github.com/PyAV-Org/PyAV) |
| charset-normalizer | 字幕编码识别 | [charset-normalizer](https://github.com/jawah/charset_normalizer) |
| imageio-ffmpeg | 调用 FFmpeg 命令行 | [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) |
| FFmpeg | 音频解码、媒体读取、内嵌字幕提取、样式预览和烧录 | [FFmpeg 许可说明](https://ffmpeg.org/legal.html) · [源代码](https://ffmpeg.org/download.html) |
| Noto Sans CJK JP / SC 2.004 | 界面与字幕预览、烧录 | [Noto CJK](https://github.com/notofonts/noto-cjk/tree/main/Sans) · [SIL Open Font License 1.1](https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/LICENSE) |
| Noto Serif JP / SC 2.003 | 日文明朝体和简体中文宋体 | [Noto Serif CJK](https://github.com/notofonts/noto-cjk/tree/main/Serif/SubsetOTF) · [SIL Open Font License 1.1](https://raw.githubusercontent.com/notofonts/noto-cjk/main/Serif/LICENSE) |

Noto Sans CJK © 2014–2021 Adobe (http://www.adobe.com/). 随包提供未经修改的日文与简体中文 Regular、Bold 字体，许可全文见源码库 `assets/NotoSansCJK-OFL.txt` 或免安装包 `app/assets/NotoSansCJK-OFL.txt`。

Noto Serif JP / SC © 2017–2024 Adobe (http://www.adobe.com/). 随包提供上游发布的日文和简体中文区域子集 Regular、Bold 文件，未经修改。许可全文见 `assets/NotoSerif-OFL.txt` 或免安装包 `app/assets/NotoSerif-OFL.txt`。

## 重新分发二进制程序

本机生成的便携包可能同时含有 Qt、PyAV 使用的动态库和 imageio-ffmpeg 提供的独立 FFmpeg 程序。不同构建的许可条件可能不同。请根据实际分发的文件核对许可，保留版权声明、许可全文和构建信息，并按适用条款提供对应版本的完整源码或获取方式。上游项目链接仅用于识别组件。
