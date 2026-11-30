---
name: software-license-audit
description: 在 Windows 电脑上做专业收费软件正版化/信创合规自查（Adobe、JetBrains、Office、Navicat、VMware、MathType 等）。通过只读扫描注册表与文件系统特征，判定软件是正版、破解还是未激活，输出合规报告。触发词：软件自查、正版化、破解版检查、信创合规、license audit、查一下是不是破解版、商用软件合规。
agent_created: true
---

# 软件正版化合规自查（Windows）

## 立场与边界

- **只做只读扫描**，绝不删除、修改任何文件。产出报告，把清理动作交给用户确认后再执行。
- 用户是自查自纠（合规需求），不是取证告发。语气客观，聚焦"风险 + 整改方案"。
- 判定是技术层面的高置信度推断，最终以购买凭证为准。报告中必须声明这一点。

## 平台闸门（先判断，再扫描）

**本技能只在 Windows 上工作。** 非 Windows 没有注册表，也没有 `Get-CimInstance SoftwareLicensingProduct`，按 Windows 指纹硬查只会得到错误结论——**不是降级使用，而是直接停止**，改用该系统自带的软件清单或公司资产管理流程。

进入扫描前先执行任一判断：

```powershell
if ($env:OS -ne "Windows_NT") { Write-Output "非 Windows 环境：停止本技能"; exit 1 }
```

```bash
python -c "import os,sys; ok=os.name=='nt'; print('平台：Windows' if ok else '非 Windows：停止本技能'); sys.exit(0 if ok else 1)"
```

判定为「非 Windows」后，只输出一句说明并结束，不要继续「扫描四步法」。

## 扫描四步法

1. **清单**：注册表卸载项（4 个 Uninstall 路径）+ `Program Files` / `Program Files (x86)` / `%LOCALAPPDATA%\Programs` 目录列举
2. **指纹**：按下方指纹库逐类检测破解特征
3. **激活态**：`Get-CimInstance SoftwareLicensingProduct` 筛 `PartialProductKey` 非空项
4. **报告**：风险分级表 + 证据明细 + 整改方案（含信创替代）

## 破解指纹库

| 软件 | 破解特征 | 关键位置 |
|---|---|---|
| **JetBrains 全家桶** | `vmoptions` 被注入 `-javaagent:<path>.jar`；`%APPDATA%\<产品名>\` 下有 `active-agt.jar` + `config\*.conf` + `plugins\{dns,hideme,power,url}.jar` = **ja-netfilter** 框架 | 用户目录 `%APPDATA%\JetBrains\<产品><版本>\<产品>64.exe.vmoptions` **优先级高于**安装目录 `bin\`，安装目录干净不代表没破解 |
| **Adobe** | `amtlib.dll` 签名被破坏/替换；`amtemu`、`GenP`、`adobe.snr.patch` 残留 | 安装目录 |
| **Office** | KMS 激活且 KMS 主机为 `127.0.0.1` 或陌生域名；存在 KMSpico / KMSAuto / Microsoft Toolkit / AutoKMS | `SoftwareLicensingProduct` 的 `KeyManagementServiceMachine` |
| **Navicat** | `Registration*CS` 下有多组伪造激活值（32 位十六进制 / 逗号分隔 SHA-256 串）。正版只会有 1 组 | `HKCU:\Software\PremiumSoft\NavicatPremium\` |
| **VMware** | `Serial` 是公开泄露 Key，且 `LicenseType=Site`、`LicenseEdition=ws.pro.vl`（批量授权） | `HKLM:\SOFTWARE\WOW6432Node\VMware, Inc.\VMware Workstation\License.ws.*` |
| **通用** | `keygen`、`crack`、`patch`、`注册机`、`激活工具` 文件 | 注意误报：Git 钩子 `applypatch-msg.sample`、Python `patchlevel.h`、`pyrsa-keygen.exe`、`jsonpatch` 包 |

## PowerShell 5.1 踩坑（按需套用）

> 以下现象来自部分 Windows + 桌面 Agent 组合，**不是 PowerShell 本身的行为**。正常情况下写 `.ps1` 或直接看 stdout 都能用；只有实际踩到再按对应条目处理。

1. **若写 `.ps1` 执行报 `ParseFile` 语法错，且文件里引号变成弯引号** ⇒ 改用内联命令，或让编辑器/工具保留 ASCII 引号。
   校验语法：
   ```
   $errs=$null; $null=[System.Management.Automation.Language.Parser]::ParseFile("<path>.ps1",[ref]$null,[ref]$errs); if($errs){...}
   ```
2. **若工具只返回 exit code、看不到 stdout** ⇒ `Set-Content -LiteralPath <out.txt> -Value $o -Encoding UTF8` 写文件，再用 Read 读。
3. **若中文输出乱码** ⇒ 脚本内输出用英文，报告正文再写中文。
4. **若复杂嵌套里 `-not` 引发解析歧义**，用 `-eq $false` 或 `if($var){}` 的真值判断。
5. 多行管道（`|` 后换行）在旧版 PowerShell 里易出问题，可改为先赋值再 `foreach`。

### 常用内联骨架

```powershell
$o=@(); $o+="=== SECTION ===";
foreach($x in $list){ if($cond){$o+="  "+$x} };
Set-Content -LiteralPath "<out.txt>" -Value $o -Encoding UTF8
```

注册表取值：
```powershell
$k=Get-Item -Path "<reg path>"; foreach($vn in $k.GetValueNames()){$o+="  "+$vn+" = "+$k.GetValue($vn)}
```

## 判定优先级原则

- **"已卸载但注册表有破解痕迹"** → 判为"历史风险，当前无侵权"，单独列一档，不要和"在用破解"混为一谈。
- **"未安装"** 直接排除（如 Adobe、Office），别让用户白紧张。
- **"装了但无注册信息"** → 判"未注册/试用"，列为待人工确认，不要直接扣破解帽子。

## 合规报告模板

扫描完成后按此表输出。**每行必须有证据**；拿不出证据的只能进「待人工确认」，不许直接下判定。

| 软件 | 版本 | 证据（注册表路径 / 文件 / 命令输出） | 判定 | 整改 | 待人工确认 |
|---|---|---|---|---|---|
| JetBrains IDEA | 2024.1 | `%APPDATA%\JetBrains\IntelliJIdea2024.1\idea64.exe.vmoptions` 含 `-javaagent:...ja-netfilter.jar` | 破解（高置信） | 卸载后改用 Community Edition，或补购正版 | 是否有采购中的授权 |
| Microsoft Office | 16.0 | `SoftwareLicensingProduct` 的 `KeyManagementServiceMachine` = `127.0.0.1` | 未激活/KMS 异常 | 改用正版密钥或订阅 | KMS 是否为内网合法服务器 |
| Navicat Premium | 16 | `HKCU:\Software\PremiumSoft\NavicatPremium\Registration*CS` 仅 1 组激活值 | 正版（高置信） | 无需处理 | 购买凭证归档 |
| Adobe Acrobat | — | 未在 Uninstall 注册表与 Program Files 中命中 | 未安装 | 无需处理 | — |

判定取值只允许：`正版（高置信）` / `破解（高置信）` / `未激活·试用` / `未注册` / `历史风险（已卸载）` / `未安装` / `待人工确认`。报告开头固定声明：**本报告为只读技术推断，不能替代法律结论，最终以购买凭证为准。**

## 整改方案速查

| 软件 | 免费/信创替代 |
|---|---|
| JetBrains 全家桶 | PyCharm/IDEA **Community Edition**（Apache 2.0，商用免费）；华为云 CodeArts IDE；VSCode + 通义灵码 |
| VMware Workstation | VirtualBox（GPL v3）；Hyper-V（Win 专业版自带）；WSL2 + Docker Desktop |
| Navicat | DBeaver（开源）、HeidiSQL（免费）、DataGrip（同 JetBrains 授权）、阿里云 DMS |
| Microsoft Office | WPS Office、永中 Office（国产信创） |
| MathType | LaTeX、Word 自带公式编辑器 |
| Adobe 全家桶 | 万兴、福昕 PDF、稿定设计（部分替代，专业场景无完整信创方案） |

> VMware Workstation Pro 的免费范围随 Broadcom 条款多次调整（个人用途曾免费，商用政策亦有变化），
> **以 Broadcom 当期授权条款为准**，不要凭记忆下结论。
> Docker Desktop 对员工 >250 人或营收 >$10M 的企业需付费。
