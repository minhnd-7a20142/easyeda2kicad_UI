# EasyEDA2Altium Workbench D

Nhánh này dùng phần ứng dụng Altium từ tag `easyeda2altium-v1.0.3`. Chạy `Build-Workbench.cmd` ở thư mục gốc trên Windows x64 với Python 3.12, Node.js/npm, PowerShell và WebView2 Runtime. Sau khi build, mở `release/EasyEDA2Altium-1.0.3-Workbench-D.exe`. Để chạy mã nguồn sau bước chuẩn bị, dùng `.venv\Scripts\python.exe workbench\overlay.py`. Lệnh `python app.py` vẫn mở giao diện cơ bản.

## Chuẩn hóa

1. Tìm linh kiện theo mã LCSC, MPN hoặc mô tả. Chọn một dòng rồi bấm **Chuẩn hóa**.
2. Chọn symbol gốc hoặc mẫu hai chân R, C, C phân cực, L, D, LED với khoảng cách 300 hoặc 400 mil. Đối chiếu gợi ý chân dương/anode với datasheet. Dấu cực được suy luận từ tên chân hoặc ký hiệu, có thể sai.
3. Chỉnh designator, comment, tham số, tên symbol và footprint. Có thể dùng {MPN}, {LCSC}, {PKG}, {TYPE}, {VALUE} và {MFR}. Mã LCSC và MPN gốc được giữ riêng.
4. Chọn footprint EasyEDA, mẫu RES/CAP hoặc footprint từ PcbLib. Mẫu Workbench dùng kích thước danh định. Kiểm tra kích thước, hướng, pad và chiều cao trước sản xuất. Kiểm tra số pad tự động không chứng minh tương thích cơ khí. Mẫu PcbLib giữ model nhúng. Với footprint EasyEDA có thể chọn STEP cục bộ và đặt X/Y/Z (mm), góc Z (độ).
5. Bấm **Áp dụng** để dùng cấu hình cho thao tác tải và import tiếp theo của mã này trong phiên. Nút **Dùng bản gốc EasyEDA** xóa cấu hình của mã đang chọn. Preview chính và Smart Size hiển thị dữ liệu nguồn, hình trong hộp thoại minh họa symbol tùy chỉnh. Kiểm tra kết quả trong Altium trước khi sử dụng.

## Kiểm thử và nguồn

Tạo thư mục `.tools` ở thư mục gốc rồi chạy `python -m unittest discover -s tests` với môi trường đã cài requirements.txt. Dữ liệu sản phẩm được truy vấn trực tuyến. Giá hiển thị theo từng nguồn, không bao gồm vận chuyển hoặc thuế.

Các mô-đun CAD, catalog, giao diện web, trình xem 3D và mẫu thụ động được điều chỉnh từ LCSC Workbench của Ufuk Şimşek. Xem [giấy phép MIT](ui/LICENSE), [thông báo bên thứ ba](ui/THIRD-PARTY.md) và [mẫu danh định](templates/README.md). Script prepare.ps1 dựng viewer từ lockfile, tải WebView2Loader từ Microsoft và kiểm tra checksum gói. Bộ cài, dữ liệu thư viện người dùng và cấu hình cá nhân không nằm trong phần mã nguồn Workbench.
