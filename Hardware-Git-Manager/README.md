# Hardware Git Manager

Hardware Git Manager là ứng dụng Windows có giao diện dành cho project phần cứng, đặc biệt là Altium Designer. Tool giúp người dùng quản lý `.gitignore`, kiểm tra project, tạo repository GitHub, commit, pull, push và clone sang máy mới mà không cần nhớ nhiều lệnh Git.

## Chức năng chính

- Quét `.PrjPcb`, `.SchDoc`, `.PcbDoc`, `.SchLib`, `.PcbLib` và các file thiết kế Altium phổ biến.
- Phát hiện tài liệu hoặc thư viện được project tham chiếu từ bên ngoài thư mục project.
- Cảnh báo file từ 50 MiB và chặn file vượt giới hạn 100 MiB của GitHub.
- Quản lý `.gitignore` bằng danh sách tích chọn và khôi phục trạng thái lần lưu gần nhất.
- Tạo repository GitHub ở chế độ **Private** hoặc **Public**.
- Commit, push và pull `--ff-only` từ giao diện.
- Clone project GitHub sang máy mới.
- Hiển thị tài khoản GitHub đang hoạt động, mở profile, đổi tài khoản hoặc đăng xuất.
- Xử lý lỗi `dubious ownership` bằng xác nhận rõ ràng cho đúng repository đã chọn.

## Lớp kiểm tra an toàn

Trước khi commit hoặc push, tool kiểm tra các file sẽ được Git theo dõi và chặn:

- GitHub token, AWS key, private key và chuỗi có dạng secret/password.
- `.env`, credentials, certificate hoặc private key không được ignore.
- Email cá nhân, đường dẫn profile Windows/Linux và đường dẫn tuyệt đối khi chuẩn bị public repository.
- Email không phải GitHub `noreply` đã tồn tại trong lịch sử commit của repository public.
- Đầu vào repository không hợp lệ hoặc có dạng tham số dòng lệnh.

Kết quả dòng lệnh được che các mẫu token và thông tin đăng nhập nhúng trong URL trước khi hiển thị. Việc quét tự động giúp giảm rủi ro nhưng không thay thế bước tự kiểm tra dữ liệu nội bộ trước khi public.

## Cài đặt bằng bộ cài

### Yêu cầu

- Windows 10 hoặc Windows 11 64-bit.
- [Git for Windows](https://git-scm.com/download/win).
- [GitHub CLI](https://cli.github.com/).
- Tài khoản GitHub đã đăng nhập bằng `gh auth login`.

Python không cần thiết khi cài từ file Setup.

### Các bước

1. Tải `Hardware-Git-Manager-Setup-x.y.z.exe` và file `.sha256` tương ứng trong phần Releases.
2. Có thể kiểm tra mã SHA-256 bằng PowerShell:

   ```powershell
   Get-FileHash .\Hardware-Git-Manager-Setup-x.y.z.exe -Algorithm SHA256
   ```

3. Chạy file Setup. Mặc định tool được cài theo tài khoản Windows hiện tại nên không cần quyền Administrator.
4. Mở **Hardware Git Manager** từ Start Menu.

Bản 1.0.0 chưa được ký bằng chứng thư code-signing thương mại nên Windows SmartScreen có thể hiển thị cảnh báo nhà phát hành chưa xác định. Chỉ chạy file tải từ Release chính thức và đối chiếu SHA-256 trước khi cài.

## Chạy trực tiếp từ source

Yêu cầu Python 3.10 trở lên, Git và GitHub CLI. Clone repository, mở thư mục `Hardware-Git-Manager`, sau đó nhấp đúp:

```text
Chay-Hardware-Git-Manager.cmd
```

Ứng dụng chỉ sử dụng thư viện chuẩn của Python khi chạy; dependency trong `requirements-build.txt` chỉ dùng để tạo bản phát hành.

## Quản lý một project hiện có

1. Chọn thư mục chứa project Altium.
2. Bấm **Quét project** và kiểm tra thư viện nằm ngoài project.
3. Bấm **Tạo/cập nhật .gitignore**.
4. Tích những file hoặc thư mục cần bỏ qua, sau đó bấm **Cập nhật .gitignore**.
5. Nhập tên repository và nội dung commit.
6. Chọn **Private** hoặc **Public**.
7. Bấm **Tạo repo + Push**.

Nút **Back to last status** khôi phục lựa chọn `.gitignore` về trạng thái của lần cập nhật gần nhất. Di chuột lên các nút để xem mô tả chức năng.

## Làm việc hằng ngày

1. Bấm **Pull** trước khi bắt đầu sửa project.
2. Chỉ để một người sửa cùng một file Altium nhị phân tại một thời điểm.
3. Sau khi hoàn thành một thay đổi logic, nhập nội dung commit rồi bấm **Commit + Push**.
4. Bấm **Refresh trạng thái** để xem branch, remote và file đang thay đổi.

Tool dùng `git pull --ff-only` và không tự tạo merge commit.

## Chuyển project sang máy mới

1. Cài Git và GitHub CLI trên máy mới, sau đó đăng nhập GitHub.
2. Mở tab **Clone sang máy mới**.
3. Nhập repository dạng `OWNER/REPOSITORY` hoặc URL GitHub hợp lệ.
4. Chọn thư mục cha và bấm **Clone project**.
5. Mở file `.PrjPcb` bằng Altium Designer.

## Menu tài khoản

Nút **Profile ▼** được nạp trước khi cửa sổ chính xuất hiện và được giữ trong session để menu mở ngay:

- Bấm tên GitHub để mở profile trên trình duyệt.
- **Đổi tài khoản…** mở GitHub CLI để chuyển hoặc đăng nhập tài khoản khác.
- **Sign out** đăng xuất tài khoản đang hoạt động.

Khởi động lại ứng dụng sau khi đổi tài khoản để nạp tài khoản mới cho session tiếp theo.

## Tạo bộ cài release

Máy build cần Python 3.10 trở lên và Inno Setup 6. Chạy:

```text
Build-Release.cmd -Version 1.0.0
```

Script sẽ:

1. Tạo môi trường build riêng trong `.build-venv`.
2. Cài phiên bản PyInstaller đã khóa trong `requirements-build.txt`.
3. Tạo ứng dụng Windows độc lập, không yêu cầu Python trên máy người dùng.
4. Tạo bộ cài per-user bằng Inno Setup.
5. Sinh file SHA-256 để kiểm tra tính toàn vẹn.

Kết quả nằm trong thư mục `release`:

```text
Hardware-Git-Manager-Setup-1.0.0.exe
Hardware-Git-Manager-Setup-1.0.0.exe.sha256
```

Các thư mục build, môi trường ảo và file release được `.gitignore` loại trừ. Nên tải file Setup và `.sha256` lên GitHub Release thay vì commit binary vào lịch sử Git.

## Quyền riêng tư

- Tool không tự lưu GitHub token hoặc mật khẩu.
- Xác thực được giao cho GitHub CLI.
- Tool không gửi project ra ngoài cho đến khi người dùng xác nhận thao tác push.
- Tool chỉ thêm một đường dẫn repository cụ thể vào `safe.directory` sau khi người dùng xác nhận; không sử dụng wildcard `*`.
- File đang bị Git theo dõi không thể được bảo vệ chỉ bằng cách thêm vào `.gitignore`; cần bỏ theo dõi hoặc làm sạch lịch sử Git nếu dữ liệu đã được commit.
