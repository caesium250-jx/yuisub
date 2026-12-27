# 第三方组件

YuiSub 的源码仓库包含项目代码与依赖清单。运行环境由用户在本机安装，依赖的版权和许可证归各自的权利人所有。版本见 [requirements.txt](requirements.txt)。

| 组件 | 用途 | 上游项目与许可信息 |
| --- | --- | --- |
| Python 3.12 | 运行环境 | [Python 软件基金会](https://docs.python.org/3.12/license.html) |
| PySide6、Shiboken6、Qt | 桌面界面和媒体播放 | [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) · [Qt 开源许可](https://www.qt.io/development/open-source-lgpl-obligations) |
| NumPy | 波形和帧时间戳计算 | [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) |
| PyAV | 媒体解析 | [PyAV](https://github.com/PyAV-Org/PyAV) |
| charset-normalizer | 字幕编码识别 | [charset-normalizer](https://github.com/jawah/charset_normalizer) |
| imageio-ffmpeg | 调用 FFmpeg 命令行 | [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) |
| FFmpeg | 音频解码、媒体读取和内嵌字幕提取 | [FFmpeg 许可说明](https://ffmpeg.org/legal.html) · [源代码](https://ffmpeg.org/download.html) |

## 重新分发二进制程序

本机生成的便携包可能同时含有 Qt、PyAV 使用的动态库和 imageio-ffmpeg 提供的独立 FFmpeg 程序。不同构建的许可条件可能不同。请根据实际分发的文件核对许可，保留版权声明、许可全文和构建信息，并按适用条款提供对应版本的完整源码或获取方式。上游项目链接仅用于识别组件。
