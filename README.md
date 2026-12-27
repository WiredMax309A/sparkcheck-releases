# Sparky 309A

[![Latest Release](https://img.shields.io/github/v/release/WiredMax309A/sparkcheck-releases?style=flat-square&color=ffb020&labelColor=0b1220)](https://github.com/WiredMax309A/sparkcheck-releases/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Android%20%2B%20Wear%20OS-ffb020?style=flat-square&labelColor=0b1220)](https://github.com/WiredMax309A/sparkcheck-releases/releases/latest)
[![Install Guide](https://img.shields.io/badge/Web%20Guide-app.wiredmax.cv%2Fsparky-ffb020?style=flat-square&labelColor=0b1220)](https://app.wiredmax.cv/sparky/)
[![WiredMax Apps](https://img.shields.io/badge/WiredMax%20Apps-app.wiredmax.cv-ffb020?style=flat-square&labelColor=0b1220)](https://app.wiredmax.cv/)

> **Install & Usage Guide / 安装与使用页面：** [https://app.wiredmax.cv/sparky/](https://app.wiredmax.cv/sparky/) · [WiredMax Apps](https://app.wiredmax.cv/)

Voice material lists for electricians. Speak the materials on site, get an itemized list. Built by a 309A licensed electrician in Ontario.

电工现场材料语音清单：在工地上说一遍要用的材料，自动整理成条目清单。安省 309A 持证电工开发。

## Download / 下载

Get the latest formal release APK from [Releases](https://github.com/WiredMax309A/sparkcheck-releases/releases/latest), or directly from [app.wiredmax.cv](https://app.wiredmax.cv).

在 [Releases](https://github.com/WiredMax309A/sparkcheck-releases/releases/latest) 下载最新正式版 APK，或从 [app.wiredmax.cv](https://app.wiredmax.cv) 直接下载。

## Install / 安装

1. Download the APK on your Android phone and tap to install. Allow "install unknown apps" for your browser/file manager if prompted.
2. Open Sparky and register with your email, then log in.
3. Create your company or join your team's company as instructed by your team lead.
4. Grant permissions when prompted: **Microphone** (voice entry), **Notifications** (draft confirmations and reminders), **Camera/Photos** (site photos, optional).

1. 在安卓手机下载 APK 点开安装，提示时允许浏览器/文件管理器「安装未知应用」。
2. 打开 Sparky，用邮箱注册后登录。
3. 创建公司，或按队长指引加入团队公司。
4. 按提示授权：**麦克风**（语音录入必需）、**通知**（草稿确认与提醒）、**相机/相册**（工地照片，可选）。

## Basic use / 基本用法

- **Voice entry**: open a work order, tap voice entry, speak materials naturally (e.g. "twenty feet of twelve-two, six receptacles, two switches"). Review the split items, edit if needed, then confirm.
- **Drafts**: entries land as drafts first; only you confirm your own drafts.
- **Code reference**: scene cards for common installations, search by task (kitchen, bathroom, panel...).
- **Calculators**: voltage drop, ampacity and other toolbox calculators.

- **语音录入**：打开工作单，点语音录入，自然说话报材料（如「12/2 线二十英尺、插座六个、开关两个」），检查拆分条目，修改后确认。
- **草稿**：录入先成草稿，只有本人能确认自己的草稿。
- **规范速查**：按场景卡片查常用安装规定，可按事务搜索（厨房、浴室、配电盘…）。
- **计算器**：压降、载流量等工具箱计算。

## Updates / 更新

Download the newest formal release from the same link and install over the old version; your data stays.

从同一链接下载最新正式版覆盖安装即可，数据保留。

## Notes / 说明

- Android only for now.
- Team beta: report issues to your team lead.

- 目前仅安卓。
- 团队内测中，问题反馈给队长。

## AI assistant entry / AI 助手录入

Let your AI assistant (Muse / Gemini) enter materials for you:

1. In Sparky, open the AI assistant entry settings and generate your personal config code ("说明书+钥匙").
2. Paste the whole config code to your AI assistant in a chat. No technical setup needed.
3. Tell your assistant the materials in plain words; it submits them to Sparky for you.
4. Entries arrive as **drafts in your own inbox** — review, edit if needed, and confirm. Only you can confirm your drafts; the team sees them after confirmation.
5. The token expires after 90 days and can be revoked anytime in the app. A leaked token can only create junk drafts in your inbox, nothing more.

让你的 AI 助手（Muse / Gemini）帮你录材料：

1. 在 Sparky 里打开 AI 助手录入设置，生成你的专属配置码（「说明书+钥匙」）。
2. 把整段配置码粘贴给你的 AI 助手，无需任何技术设置。
3. 用大白话告诉助手材料，它会替你提交到 Sparky。
4. 录入先进入**你自己的待确认草稿**，检查、修改后确认；只有本人能确认，确认后团队才可见。
5. 令牌 90 天过期，可随时在 app 里撤销。令牌泄露最多在你收件箱产生垃圾草稿，无其他风险。

## Watch app / 手表 app

Sparky has a native Wear OS companion app (same APK package family, sideload to watch via wireless debugging like other Wear apps, or install from the phone companion app if offered):

- **Lockbox code**: today's site lockbox code on your wrist, no phone needed at the door.
- **Parking ticket guard**: parking timer with wrist vibration before your paid parking expires.
- **Service-call timesheet**: tap clock-in on the watch when you arrive at the job site to start timing; tap clock-out when you leave to stop, and the hours are automatically submitted to a new work order.
- **Draft notifications**: new-draft and reminder pushes mirror to the watch.
- **Voice entry via watch AI assistant**: with AI assistant entry set up, speak materials to Muse on your watch; drafts land in your inbox for phone confirmation.

Sparky 有原生 Wear OS 手表伴侣 app（无线调试推送安装，同其他手表 app；或手机配套 app 提示时安装）：

- **锁盒密码**：当天工地锁盒密码抬腕可见，门口不用掏手机。
- **停车防抄牌**：停车计时，付费停车到期前手表震动提醒挪车。
- **工时打卡**：Service call 到达工作地点后在手表点击打卡开始计时，离开时再点击打卡结束计时，工时自动提交到新建工作单。
- **草稿通知**：新草稿与提醒推送同步到手表。
- **手表 AI 助手录入**：配好 AI 助手录入后，对手表 Muse 说材料，草稿进收件箱手机确认。
