# EasyEDA Loader Server

Web service tìm linh kiện theo **LCSC Part # / MPN**, chuyển đổi thành thư viện
Altium, cập nhật Excel catalog, rồi commit và push vào một repository GitHub riêng.
Máy thiết kế chỉ cần clone repository thư viện một lần và chạy `git pull` để nhận
`.SchLib`, `.PcbLib`, model 3D nhúng và catalog mới nhất.

## Luồng hoạt động

1. Người dùng đăng nhập web và tìm linh kiện.
2. Khi bấm **Import**, job được đưa vào hàng đợi để tránh hai lần cùng ghi thư viện.
3. Server chạy `git pull --ff-only`, chuyển đổi linh kiện và chỉ stage ba file đã cấu hình.
4. Server commit và push lên nhánh thư viện. Không force-push và không tự xử lý xung đột.
5. Laptop/PC chạy `git pull` trong repo thư viện.

## Yêu cầu

- Một server Linux có Docker/Compose và HTTPS reverse proxy.
- Một repository GitHub dành riêng cho thư viện Altium, đã clone trên server.
- Deploy key SSH có quyền ghi, chỉ cấp cho repository thư viện. Không dùng key GitHub
  cá nhân dùng chung cho nhiều repo.

## Cài đặt bằng Docker

1. Clone repo source này lên server.
2. Clone repo thư viện vào `/srv/easyeda-library` bằng SSH.
3. Tạo deploy key riêng và lưu tại `/srv/easyeda-git-ssh/id_ed25519`; thêm public key
   vào **GitHub repository → Settings → Deploy keys → Allow write access**.
4. Lưu host key GitHub đã xác minh vào `/srv/easyeda-git-ssh/known_hosts`.
5. Tại thư mục `server`, sao chép `.env.example` thành `.env` và điền cấu hình.
6. Tạo mật khẩu hash (lệnh hỏi mật khẩu, không hiện ký tự):

   ```powershell
   .venv\Scripts\python.exe server\tools\hash_password.py
   ```

   Dán kết quả vào `APP_PASSWORD_HASH`. Tạo `APP_SECRET_KEY` bằng bộ sinh ngẫu nhiên
   của trình quản lý mật khẩu; tối thiểu 32 ký tự.
   Đặt `SOURCE_CODE_URL` tới đúng tag/commit source mà người dùng web có quyền truy
   cập; server sẽ hiện liên kết này ở cuối trang.
   Đặt `APP_TRUSTED_HOSTS` thành hostname thật của website; không dùng ký tự `*`.
7. Chạy `docker compose up -d --build` trong thư mục `server`.
8. Reverse proxy HTTPS tới `127.0.0.1:8080`. Không mở trực tiếp cổng này ra Internet.

File `.env`, database job và thư mục secret đã được `.gitignore`; không commit chúng.

## Cấu hình đường dẫn thư viện

Ba đường dẫn sau phải là đường dẫn tương đối bên trong repo thư viện:

```dotenv
LIBRARY_SCHLIB=Altium/Library.SchLib
LIBRARY_PCBLIB=Altium/Library.PcbLib
LIBRARY_CATALOG=Altium/Library_Catalog.xlsx
```

Repo thư viện trên server phải sạch. Nếu có thay đổi chưa commit hoặc `git pull
--ff-only` phát hiện xung đột, job sẽ dừng và không ghi đè dữ liệu.

## Chạy thử trên máy phát triển

Cài dependencies từ `server/requirements.txt`, cấu hình các biến môi trường tương
đương `.env.example`, sau đó chạy `python server/run.py`. Chế độ này chỉ lắng nghe
`127.0.0.1`; bản public phải dùng Waitress trong Docker và HTTPS reverse proxy.

Chạy test:

```powershell
.venv\Scripts\python.exe -m unittest discover -s server\tests -v
```

## Bảo mật

- Web dùng mật khẩu hash, CSRF token, cookie `HttpOnly/SameSite/Secure`, giới hạn thử
  đăng nhập và security headers.
- Không nhập GitHub token vào `.env`; triển khai mặc định dùng SSH deploy key giới
  hạn đúng repo thư viện.
- Chỉ ba file thư viện đã cấu hình được stage. Server không dùng `git add -A`, không
  reset, không force-push và không tự xóa thay đổi ngoài phạm vi.
- Nên giới hạn truy cập bằng VPN hoặc reverse proxy có SSO nếu server dùng cho nhóm.

## Giấy phép bắt buộc lưu ý

Converter phụ thuộc `altium-monkey`, được phát hành theo **AGPL-3.0-or-later**. Khi
cho người khác tương tác với bản server qua mạng, người vận hành phải cung cấp
Corresponding Source của phiên bản đang chạy theo các điều khoản AGPL. Không triển
khai dịch vụ đóng nguồn trước khi tự kiểm tra nghĩa vụ giấy phép. Xem
`LICENSE-NOTICE.md` và giấy phép upstream để biết nguồn chính xác.

## Trạng thái hiện tại

Đây là MVP chạy độc lập với Altium nhờ `altium-monkey`. Cần kiểm thử thực tế bằng
một bản sao repository thư viện trước khi trỏ vào thư viện chính, đặc biệt với các
primitive EasyEDA phức tạp chưa được converter hỗ trợ hoàn toàn.
