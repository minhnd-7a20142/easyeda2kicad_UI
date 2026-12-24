> [Xem hướng dẫn hiện hành cho Workbench 2.1 Beta](HUONG-DAN-WORKBENCH.md)

## Workbench 2.0 Beta

Dựng bằng Build-Workbench.cmd trên Windows với Python 3.12, Node.js và WebView2 Runtime. Kiểm thử bằng python -m unittest discover -s tests. Dùng bản sao thư viện khi đánh giá bản beta.

- Giữ tải riêng SYM, FOOT, 3D, Import, đường dẫn đích và catalog. Ctrl+F tìm kiếm. Ctrl+M xem lại kết quả chuyển đổi tạm. Đọc lại SchLib và PcbLib trước khi quyết định nhập.
- Smart Size cho phép lưu và tải các đường đo thủ công theo mã và hình học. Trong STEP, giữ Shift và nhấp hai điểm. Kích thước từ lưới, khe hở và gợi ý dịch tâm chỉ dùng để kiểm tra sơ bộ. Đối chiếu bản vẽ cơ khí, chiều chân 1 và cực tính trước khi duyệt. Mẫu IC, connector, relay, BJT và MOSFET là khối chữ nhật giữ tên và số chân.
- Dữ liệu làm việc và log nằm trong %LOCALAPPDATA%\EasyEDA2Altium\Workbench. Profile đã lưu dùng bản chụp linh kiện. Kiểm tra lại khi nguồn thay đổi. Giá BOM chỉ cộng các dòng có báo giá. Ứng viên cùng package hoặc cùng bố trí pad cần kiểm tra tương thích điện và cơ.
- Đóng chương trình đang ghi thư viện trước khi import. Bản sao từng lần ghi nằm trong .workbench-revisions cạnh SchLib. Dự trù dung lượng cho nhiều bản sao. Mỗi mã BOM là một lần ghi riêng. Dừng lô vẫn giữ các mã đã ghi. Có thể phục hồi qua lịch sử. Việc thay từng file có kiểm tra và hoàn tác khi lỗi, vẫn cần xem lại phiên pending sau sự cố mất điện.
- Đồng bộ ngược từ catalog giới hạn ở Manufacturer. Dùng rename để giữ phiên bản cũ. Nếu có %ProgramData%\EasyEDA2Altium\roles.json, dùng đối tượng JSON ánh xạ tên miền và tài khoản Windows viết thường sang owner, approver, editor hoặc viewer. Mặc định owner khi thiếu file. Đây là giới hạn thao tác trong ứng dụng. Phân quyền tệp thực tế do Windows quản lý.
