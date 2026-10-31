# 🌌 Antigravity Mobile Remote (Siêu Nhẹ)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Release](https://img.shields.io/github/v/release/ntphongvr-del/antigravity-mobile-remote?color=blue)](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases)
[![Build & Test](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml/badge.svg)](https://github.com/ntphongvr-del/antigravity-mobile-remote/actions/workflows/test.yml)
[![APK Size](https://img.shields.io/badge/Dung_lượng_APK-~49_KB-brightgreen.svg)]()
[![Zero Config](https://img.shields.io/badge/Windows-File_Exe_1_Click-orange.svg)]()

> **Công cụ điều khiển và đồng hành di động siêu nhẹ, không cần cài đặt dành cho Google Antigravity IDE.**  
> Theo dõi suy nghĩ của Agent theo thời gian thực, duyệt lệnh terminal từ xa và gửi yêu cầu lập trình trực tiếp từ điện thoại qua mạng 4G/5G.

[🌐 Read English documentation here (README.md)](README.md)

---

## 📸 Giao Diện Trực Quan

<p align="center">
  <img src="screenshot.png" width="820" alt="Giao diện Antigravity Mobile Remote" />
</p>

---

## ⚡ 3 Bước Khởi Động Nhanh (Dành Cho Windows)

Không cần cài Python, Git hay cấu hình môi trường phức tạp!

1. **Tải & Chạy `AntigravityRemote.exe`**:
   - Tải file chạy [`AntigravityRemote.exe`](https://github.com/ntphongvr-del/antigravity-mobile-remote/releases) mới nhất tại mục Releases.
   - Mở file `.exe`. Trong lần chạy đầu tiên, phần mềm sẽ tự động tải và xác thực mã SHA-256 của Cloudflare tunnel về thư mục an toàn `%LOCALAPPDATA%\AntigravityRemote\`.
2. **Quét Mã QR**:
   - Màn hình console sẽ hiện mã QR ghép nối, đường link Cloudflare tunnel và link trang quản trị Host (`http://localhost:5678/host`).
   - Quét mã QR bằng camera điện thoại (Safari trên iPhone hoặc Chrome trên Android) hoặc mở trực tiếp đường link.
3. **Xác Nhận & Ghép Nối**:
   - Khi nhập Email trên điện thoại, nhìn vào màn hình máy tính (hoặc trang Host Manager) để lấy mã xác thực 6 chữ số.
   - Nhập mã 6 chữ số vào điện thoại để hoàn tất ghép nối an toàn. Bắt đầu điều khiển từ xa ngay lập tức!

---

## 📋 Yêu Cầu Hệ Thống

- **Hệ điều hành máy tính:** Windows 10 / 11 (64-bit) hoặc Linux/macOS (qua mã nguồn Python).
- **Phần mềm IDE:** Google Antigravity IDE đang mở trên máy tính.
- **Thiết bị di động:**
  - **Android:** Android 8.0 trở lên (sử dụng file APK siêu nhẹ `~49 KB` hoặc trình duyệt Chrome).
  - **iOS:** iOS 14 trở lên (Safari PWA - hỗ trợ "Thêm vào Màn hình chính").
- **Mạng:** Kết nối Internet thông thường cho cả điện thoại và máy tính (không cần mở cổng mạng / Port Forwarding nhờ công nghệ Cloudflare Tunnel).

---

## ✨ Tính Năng Nổi Bật

- 🚀 **File Chạy Duy Nhất Cho Windows (`.exe`):** Đóng gói trọn gói thành file `AntigravityRemote.exe` duy nhất. Không cần cài đặt Python hay thư viện phụ thuộc.
- 🔔 **Thông Báo & Phê Duyệt Lệnh Từ Xa:** Bạn có thể tắt màn hình điện thoại khi Agent đang làm việc. Khi Agent hoàn thành turn hoặc cần phê duyệt (lệnh terminal, thay đổi tệp), điện thoại sẽ nhận thông báo. Bạn có thể Phê duyệt (Approve), Từ chối (Reject) hoặc Dừng khẩn cấp (Emergency Stop) ngay trên điện thoại.
- 🛡️ **Bảo Vệ Nghiêm Ngặt Khỏi Lệnh Nguy Hiểm:** Các lệnh huỷ diệt (`rm -rf`, `git reset --hard`, `del /f`, format ổ đĩa) bắt buộc phải qua 2 bước xác nhận thủ công trước khi Agent được phép chạy.
- 📷 **Ghép Nối QR Siêu Tốc:** Tự động tạo mã QR trên cả terminal dòng lệnh lẫn giao diện web máy tính.
- 📱 **App Android Siêu Nhẹ (~49 KB):** Khởi động tức thì, không tốn pin, tối ưu tăng tốc phần cứng WebView.
- 🌐 **PWA Toàn Diện:** Trải nghiệm ứng dụng toàn màn hình mượt mà trên iPhone và Android mà không bắt buộc cài ứng dụng ngoài.
- ⚡ **Thực Thi Trực Tiếp Qua Connect-RPC:** Lệnh gửi từ điện thoại được truyền thẳng vào Language Server của Antigravity (`LanguageServerService/SendUserCascadeMessage`), đánh thức Agent lập tức.
- 🔒 **Bảo Mật Cục Bộ Cao:** Dữ liệu token được lưu tại `%LOCALAPPDATA%\AntigravityRemote\data`. Toàn bộ thao tác quản trị máy chủ (xem mã ghép nối, bật tắt tự khởi động, ngắt kết nối thiết bị) chỉ cho phép truy cập trực tiếp từ chính máy tính (`127.0.0.1`).

---

## 🛠️ Dành Cho Lập Trình Viên & Tự Build Mã Nguồn

### Chạy trực tiếp bằng Python
```bash
git clone https://github.com/ntphongvr-del/antigravity-mobile-remote.git
cd antigravity-mobile-remote
pip install -r requirements.txt
python start_bridge.py
```

### Đóng gói `AntigravityRemote.exe` bằng PyInstaller
```bash
pip install pyinstaller
python -m PyInstaller --onefile --clean --name AntigravityRemote --icon "web/app_icon.ico" --add-data "web;web" --add-data "android/Antigravity_Remote.apk;android" start_bridge.py
```
File thực thi nằm tại thư mục `dist/AntigravityRemote.exe`.

### Tự biên dịch file APK Android
```bash
cd android
python build_apk.py
```

### CI & Tự Động Hoá (GitHub Actions)
- `.github/workflows/test.yml`: Tự động chạy toàn bộ bài kiểm tra unit & integration test trên Windows và Ubuntu.
- `.github/workflows/release.yml`: Tự động build file `AntigravityRemote.exe`, `Antigravity_Remote.apk` và tạo GitHub Release khi tạo thẻ tag `v*`.

---

## ❓ Câu Hỏi Thường Gặp (FAQ) & Khắc Phục Lỗi

### H: Console báo "Antigravity not detected, open Antigravity IDE first"?
**Đ:** Thông báo này cho biết Antigravity IDE chưa được mở hoặc đang khởi động. Hãy đảm bảo bạn đã mở Google Antigravity IDE và mở một dự án. Khi IDE chạy, Bridge sẽ tự động nhận diện database và cổng Language Server.

### H: Tại sao điện thoại lại yêu cầu mã xác nhận 6 số?
**Đ:** Để bảo vệ máy tính của bạn trước truy cập trái phép từ Internet. Khi bạn nhập Email trên điện thoại, mã 6 số sẽ chỉ hiển thị duy nhất trên màn hình máy tính của bạn. Người ngoài không thể xem được mã này nếu không nhìn thấy màn hình máy tính của bạn.

### H: Làm sao để Bridge tự khởi động cùng Windows?
**Đ:** Trên máy tính, truy cập trang `http://localhost:5678/host` và tick chọn ô **"Khởi động cùng Windows"**. Hệ thống sẽ tạo một shortcut trong thư mục Startup của người dùng.

### H: Làm thế nào khi bị mất điện thoại hoặc muốn ngắt kết nối?
**Đ:** Mở trang `http://localhost:5678/host` trên máy tính, tìm thiết bị trong danh sách và bấm **"Ngắt kết nối" (Revoke)**. Thiết bị đó sẽ lập tức bị thu hồi quyền truy cập và đá văng ra ngoài.

---

## 📄 Bản Quyền

Dự án phát hành theo giấy phép mã nguồn mở [MIT License](LICENSE).
