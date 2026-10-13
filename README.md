# EasyEDALoader với thư viện đích tùy chọn

## Hardware Git Manager

Repo có thêm giao diện chuyên quản lý version cho project phần cứng/Altium bằng GitHub:

```text
Hardware-Git-Manager\Chay-Hardware-Git-Manager.cmd
```

Tool có thể quét `.PrjPcb`, phát hiện thư viện nằm ngoài project, cảnh báo file lớn,
tạo `.gitignore` dành cho Altium, tạo repository GitHub private, pull, commit/push và
clone project sang máy mới. Xem hướng dẫn tại `Hardware-Git-Manager\README.md`.

Repo này cài bản **EasyEDALoader v1.0.1 đã bổ sung chọn thư viện đích** vào Altium Designer. Các chức năng tìm linh kiện, tạo symbol, footprint và tải model 3D của plugin gốc vẫn được giữ nguyên.

## Cài trên máy mới

Yêu cầu:

- Windows 10/11.
- Altium Designer 24 đã được cài.

Thực hiện:

1. Clone repo này.
2. Đóng Altium Designer.
3. Chạy `Install-EasyEDALoader.cmd`.
4. Chấp nhận hộp thoại quyền Administrator.
5. Bộ cài dùng plugin đã đóng gói sẵn trong `plugin-dist` và mở cửa sổ chọn thư viện.
6. Chọn `.SchLib` và `.PcbLib` thật cần cập nhật rồi bấm **Lưu thư viện đích**.
7. Mở lại Altium Designer, mở một schematic và chọn menu **EasyEDA Loader**.

## Bộ cài giao diện EasyEDA → Altium độc lập

Tải `EasyEDA2Altium-Setup-<version>.exe` từ GitHub Releases để cài giao diện
import trực tiếp vào `.SchLib`/`.PcbLib` mà không cần cài Python. Cấu hình thư viện
đã bấm Save được lưu tại `%LOCALAPPDATA%\EasyEDA2Altium\library-targets.json` và
được giữ lại khi nâng cấp hoặc gỡ ứng dụng.

Để tự build bộ cài, cài Python 3.10+ và Inno Setup 6 rồi chạy:

```text
Build-EasyEDA2Altium-Release.cmd
```

## Đổi thư viện đích

1. Đóng Altium Designer.
2. Chạy `Chon-Thu-Vien.cmd`.
3. Chọn hai file thư viện mới.
4. Bấm **Lưu thư viện đích**.
5. Mở lại Altium.

Đường dẫn đã chọn được lưu theo từng máy tại:

```text
%LOCALAPPDATA%\EasyEDALoader\library-paths.json
```

Plugin mở trực tiếp hai file `.SchLib` và `.PcbLib` trong cấu hình; không dùng symbolic link. Nếu chưa có cấu hình, plugin vẫn dùng hai file mặc định trong `%USERPROFILE%\Documents\AltiumEE`.

Khi nâng cấp từ bản Link Manager cũ, tool sẽ gỡ symbolic link cũ và khôi phục file mặc định gần nhất từ:

```text
EasyEDA.schlib.before-link.YYYYMMDD_HHMMSS.bak
EasyEDA.pcblib.before-link.YYYYMMDD_HHMMSS.bak
```

Nút **Dùng mặc định** xóa cấu hình tùy chọn. Tool không xóa thư viện đích.

## Gỡ cài đặt

1. Đóng Altium Designer.
2. Chạy `Uninstall-EasyEDALoader.cmd`.
3. Giữ chọn hai tùy chọn mặc định nếu muốn xóa plugin, gỡ symbolic link và xóa cấu hình máy hiện tại.
4. Xác nhận **Gỡ cài đặt**.

Tool xóa `EasyEDA-Loader` trong Altium Extensions, xóa mục `EasyEDA-Loader` khỏi registry của Altium và tạo bản sao registry trước khi sửa. Nó không xóa các thư viện đích mà bạn từng chọn.

## Cài lại EasyEDALoader nguyên gốc

1. Đặt release đã giải nén tại `E:\Downloads\Programs\EasyEDALoader`, bên trong phải có thư mục `dist`.
2. Đóng Altium Designer.
3. Chạy `Cai-EasyEDALoader-Goc.cmd` và chấp nhận quyền Administrator.

Tool không dùng `Deploy.ps1` hoặc `_Shared.ps1`. Nó xóa bản plugin tùy chỉnh, xóa cấu hình chọn thư viện của bản tùy chỉnh, cài nguyên các file trong `dist` và đăng ký lại extension. Các file `.SchLib/.PcbLib` của người dùng không bị xóa.

## Sử dụng EasyEDALoader

- Tìm bằng LCSC Part # hoặc MPN.
- Xem symbol, footprint, thông tin linh kiện và model 3D.
- Chọn linh kiện rồi bấm **Add to Library**.
- Plugin tạo symbol, footprint, tải STEP, liên kết symbol với footprint và đặt linh kiện vào schematic đang mở.

Ví dụ kiểm thử: `C2970074`.

## Lưu ý an toàn

- Luôn đóng Altium trước khi cài plugin hoặc đổi thư viện đích.
- Bộ cài yêu cầu Administrator để ghi vào Altium Extensions. Link Manager mới không cần Administrator trong trường hợp thông thường.
- Tool không tự đóng Altium để tránh mất tài liệu chưa lưu.
- Hãy kiểm tra pin mapping, kích thước footprint và vị trí model 3D trong Altium trước khi sản xuất.
- File `%LOCALAPPDATA%\EasyEDALoader\library-paths.json` chỉ lưu cấu hình máy hiện tại và không được đưa lên Git.

## Thành phần đã phát triển trước đó

Các phần scanner Altium và prototype importer độc lập vẫn được giữ nguyên trong `scripts/`, `src/` và `app.py`. Chúng không bắt buộc cho luồng EasyEDALoader hiện tại.

## Nguồn và giấy phép

EasyEDALoader được phát triển từ mã nguồn chính thức của dự án và giữ nguyên giấy phép GPL-3.0. Xem `THIRD_PARTY_NOTICES.md`.

