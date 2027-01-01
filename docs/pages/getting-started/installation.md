---
description: Install tgrtmp with pip on Linux, macOS or Windows, with the compiler and the OpenSSL files that it needs.
---

# Installation

You need Python {{ python }} or newer, a C++ compiler and the development files of OpenSSL. pip builds the package on your machine.

=== "Debian, Ubuntu"

    ```bash
    sudo apt install build-essential python3-dev libssl-dev
    {{ install }}
    ```

=== "Fedora, RHEL"

    ```bash
    sudo dnf install gcc-c++ python3-devel openssl-devel
    {{ install }}
    ```

=== "Alpine"

    ```bash
    apk add build-base python3-dev openssl-dev
    {{ install }}
    ```

=== "macOS"

    ```bash
    xcode-select --install
    brew install openssl@3
    {{ install }}
    ```

=== "Windows"

    Install Visual Studio Build Tools with the C++ workload. Then get OpenSSL with [vcpkg](https://github.com/microsoft/vcpkg), in PowerShell:

    ```powershell
    git clone https://github.com/microsoft/vcpkg C:\vcpkg --depth 1
    C:\vcpkg\bootstrap-vcpkg.bat
    C:\vcpkg\vcpkg install openssl:x64-windows
    $env:CMAKE_PREFIX_PATH = "C:\vcpkg\installed\x64-windows"
    {{ install }}
    ```

Check it:

```bash
python -c "import tgrtmp; print(tgrtmp.__version__)"
```

This prints the version, such as `{{ version }}`. tgrtmp has no Python dependencies and does not need FFmpeg to run. You only want [FFmpeg](https://ffmpeg.org) for files that have to be [converted first](../guides/files.md).

## When the build fails

| The message says | What is missing |
| --- | --- |
| `tgrtmp needs the OpenSSL development headers to build` | The OpenSSL package from above. The library alone is not enough. |
| `Could NOT find Python` | The development files of your Python, such as `python3-dev` |
| `No CMAKE_CXX_COMPILER could be found` | A C++ compiler |

If the compiler or OpenSSL is in an unusual place, `CMAKE_PREFIX_PATH` tells the build where to look.

## From source

To work on the library itself, run this in a clone of the [repository](https://github.com/AYMENJD/tgrtmp):

```bash
pip install --group test .
pytest -n auto tests
```

`--group` needs pip 25.1 or newer, and the tests need FFmpeg. They bring their own server and never connect to Telegram.
