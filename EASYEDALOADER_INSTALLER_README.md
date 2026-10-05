# Bộ cài EasyEDALoader cho Altium

Bộ cài Windows này chứa sẵn bản EasyEDALoader tùy chỉnh của repository. Trên máy
mới, người dùng chỉ cần chạy file Setup; không cần clone source hoặc cài Python.

## Yêu cầu

- Windows 10/11 64-bit.
- Altium Designer đã được cài đặt.
- Quyền Administrator để cập nhật Altium Extensions trong `C:\ProgramData`.

## Cài đặt

1. Đóng Altium Designer và lưu toàn bộ tài liệu đang mở.
2. Tải file `EasyEDALoader-Setup-<version>.exe` cùng file `.sha256` từ GitHub Release.
3. Đối chiếu SHA-256 nếu cần:

   ```powershell
   Get-FileHash .\EasyEDALoader-Setup-<version>.exe -Algorithm SHA256
   ```

4. Chạy file Setup và chấp nhận UAC.
5. Bộ cài tự phát hiện bản Altium mới nhất, sao lưu `ExtensionsRegistry.xml`, chép
   plugin và đăng ký extension.
6. Chọn `.SchLib` và `.PcbLib` đích khi cửa sổ quản lý thư viện xuất hiện. Có thể
   đóng cửa sổ này để dùng thư viện EasyEDA mặc định trong `Documents\AltiumEE`.
7. Mở lại Altium Designer và chọn menu **EasyEDA Loader** trong schematic.

## Đổi thư viện hoặc sửa cài đặt

Mở Start Menu → **EasyEDALoader for Altium**:

- **Chọn thư viện đích** để đổi `.SchLib/.PcbLib`.
- **Cài lại EasyEDALoader** để sửa hoặc đăng ký lại plugin.
- **Gỡ cài đặt** để xóa plugin và cấu hình máy hiện tại.

Uninstaller không xóa các file thư viện đích mà người dùng đã chọn. Registry của
Altium được sao lưu trước khi thay đổi.

## Lưu ý

- Không chạy cài đặt, sửa chữa hoặc gỡ cài đặt khi Altium đang mở.
- Bản phát hành chưa có chữ ký code-signing thương mại nên Windows SmartScreen có
  thể hiển thị cảnh báo nhà phát hành chưa xác định.
- Hãy kiểm tra pin mapping, kích thước footprint và vị trí model 3D trước khi sản xuất.
- Mã nguồn tương ứng và giấy phép GPL-3.0 có trong repository phát hành.
