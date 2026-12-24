# Hướng dẫn sử dụng EasyEDA2Altium Workbench 2.1 Beta

Dành cho Windows x64. Workbench tìm linh kiện LCSC/EasyEDA, xem và đo CAD ngay trong ứng dụng, chuẩn hóa dữ liệu, xuất file riêng và quản lý thư viện Altium.

**Lần đầu sử dụng** — Mở ứng dụng, nhập **C25804**, nhấn **Enter**, chọn dòng kết quả. Dùng **Xem Altium** để kiểm tra bản chuyển đổi tạm. Sau đó chọn đúng cách lưu trong bảng dưới.

| Bạn muốn làm gì? | Nút cần dùng | Nơi nhận dữ liệu |
|---|---|---|
| Lấy một file để kiểm tra hoặc gửi đồng nghiệp | Tải SYM…, Tải FOOT…, Tải 3D… | Tệp do bạn chọn |
| Bổ sung linh kiện vào thư viện hiện có | Import linh kiện đã chọn | SchLib, PcbLib và catalog trên cửa sổ chính |
| Dùng một hình điện trở cho nhiều giá trị | DbLib → Đối chiếu trước khi ghi → Ghi DbLib | Bộ thư viện riêng trong thư mục DbLib |
| Tính chi phí hoặc nhập nhiều mã | BOM / Lô → Tính BOM, sau đó chọn Xuất Excel hoặc Import lô | Báo giá Excel hoặc thư viện thông thường |

**Mục lục** · [Cài đặt](#cai) · [Tìm kiếm và so sánh](#tim) · [Preview và Smart Size](#cad) · [Chuẩn hóa](#chuan) · [Tải và import](#nhap) · [DbLib](#db) · [Catalog và khôi phục](#khoiphuc) · [BOM](#bom) · [Duyệt và phân quyền](#quyen) · [Giao diện và phím tắt](#ui) · [Xử lý lỗi](#loi)

<a id="cai"></a>
## 1. Cài đặt và mở ứng dụng

### Nếu đã có EXE

1. Mở **EasyEDA2Altium-2.1-Beta.exe**. Kiểm tra thanh tiêu đề có **Workbench 2.1 Beta**.
2. Máy cần Microsoft Edge WebView2 Runtime cho Preview. Tìm kiếm, tải dữ liệu, ảnh, báo giá và STEP từ nguồn trực tuyến cần Internet.
3. Để dùng DbLib qua Excel, máy chạy Altium cần trình điều khiển **Microsoft.ACE.OLEDB.12.0** phù hợp với kiến trúc của Altium. Bộ mẫu đã kết nối trên Altium Designer 25.1.2 với ACE 64-bit.
4. Khi đánh giá bản Beta, chọn thư mục thử hoặc bản sao thư viện. Đóng các tệp đích đang mở trong Excel và Altium trước khi ghi.

### Nếu tải mã nguồn từ GitHub

Chọn nhánh **codex/workbench-v2**, tải ZIP rồi giải nén hoặc chạy các lệnh dưới đây trong PowerShell. Cài trước Git nếu dùng lệnh clone, Python 3.12 x64 có Python Launcher, Node.js có npm, PowerShell và WebView2 Runtime.

```powershell
git clone --branch codex/workbench-v2 --single-branch https://github.com/minhnd-7a20142/easyeda2kicad_UI.git
Set-Location easyeda2kicad_UI
.\Build-Workbench.cmd
.\release\EasyEDA2Altium-2.1-Beta.exe
```

Nếu đã giải nén ZIP, mở PowerShell tại thư mục chứa **Build-Workbench.cmd** và chạy hai dòng cuối. Lần đầu build cần mạng để lấy thư viện Python, WebView2Loader và các gói npm. Tệp **Install-EasyEDALoader.cmd** thuộc plugin EasyEDALoader riêng. Chạy **app.py** chỉ mở giao diện cơ bản.

Sau khi build thành công, có thể chạy trực tiếp mã nguồn hoặc kiểm thử từ thư mục gốc.

```powershell
.\.venv\Scripts\python.exe workbench\overlay.py
New-Item -ItemType Directory -Force .tools
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

<a id="tim"></a>
## 2. Tìm kiếm, lọc và so sánh

1. Nhấn **Ctrl+F**, gõ mã LCSC như `C25804`, MPN như `0603WAF1002T5E` hoặc mô tả như `10k 0603`. Nhấn **Enter** hoặc **Tìm linh kiện**.
2. Chọn **Tất cả** để kết hợp nguồn, **LCSC / MPN** khi biết mã hoặc **Tên / mô tả** khi tìm theo từ khóa. Dùng **‹** và **›** để chuyển trang. Mã LCSC chính xác được tra trực tiếp.
3. Mở **Bộ lọc** hoặc **Linh kiện → Bộ lọc nâng cao**. Chọn nhóm, phân nhóm, package, hãng, tồn tối thiểu và cách sắp xếp. Ô **Thông số chứa (AND)** yêu cầu có đủ các từ, ví dụ `0603 1%`. Đây là tìm theo văn bản. Dùng **Xóa bộ lọc → Áp dụng** để bỏ điều kiện. Bỏ riêng dấu chọn **Chỉ còn hàng JLCPCB** khi cần.
4. Chọn một dòng. **FP** biểu thị footprint, **3D** biểu thị model. Dấu **…** cho biết đang chờ xác minh. Dấu **—** ở giá hoặc tồn kho là thiếu dữ liệu. Danh sách có thể hiện trước giá. Nếu lọc hoặc sắp xếp theo tồn kho hay giá, hãy đợi dữ liệu liên quan.
5. Lượt tìm giống nhau có thể dùng kết quả lưu trong 2 phút. **Thử lại** chạy lại từ trang đầu, bỏ qua bộ nhớ đệm truy vấn này. Khi nguồn lỗi, xem nhãn **Cache** và thời điểm dữ liệu. **Dừng** ngăn hiển thị kết quả tìm cũ, yêu cầu mạng đang chạy có thể còn tiếp tục.

### Xem chi tiết và chọn ứng viên

- Nhấp ảnh để phóng lớn, nhấn **Esc** đóng ảnh. **LCSC ↗** và **Mở datasheet** mở liên kết ngoài. **Tải PDF** lưu bản cục bộ khi có đường dẫn.
- So giá LCSC và JLCPCB theo các mốc 1, 100, 1.000 và 10.000 chiếc. Cột đơn giá trong bảng kết quả dùng mốc 1.000 chiếc. **Linh kiện → Thông số và nguồn** hiển thị thông tin nguồn cung cấp, gồm MOQ, SPQ hoặc vòng đời khi có.
- Bấm **★** để thêm hoặc bỏ yêu thích. Mở lại từ **Linh kiện → Yêu thích** hoặc **Đã tìm**. Chọn dòng rồi nhấn **Chọn** hoặc nhấp đúp để tìm lại.
- Chọn từng mã rồi bấm **+ So sánh**. Có thể tìm tiếp mã khác và giữ tối đa 5 mã. Bấm lại trên mã đã chọn để bỏ. **So sánh** mở bảng MPN, hãng, package, tồn, giá và các thông số có sẵn.
- **Linh kiện → Mã cùng package** tìm các ứng viên theo package, nhóm nếu có và giá tăng. Trước khi thay thế, đối chiếu pinout, thông số điện, dung sai, kích thước, chiều cao và datasheet.

<a id="cad"></a>
## 3. Preview, Smart Size và kiểm tra sau chuyển đổi

### 3.1. Xem dữ liệu EasyEDA

Chọn dòng rồi bật **Preview 2D / 3D**. Nhấp đúp dòng để yêu cầu xem linh kiện. Bấm **Ẩn Preview** để tăng diện tích bảng. Trong vùng CAD, cuộn chuột để thu phóng, kéo để di chuyển và nhấp đúp để đặt lại.

- **Symbol** — Mở **Pins** nếu có. Trỏ hoặc nhấp vào chân để đối chiếu pad tương ứng. Dùng mũi tên trên symbol nhiều phần để xem từng phần.
- **Footprint** — Kiểm tra pad 1, cực tính, số pad, lỗ và đường bao. Chọn **3D** khi model tải xong. Kéo để xoay, cuộn để phóng to. Dùng **Comp.** và **PCB** để đổi độ trong suốt, nhấn **2** để về 2D.
- **Measure (M)** — Nhấp hai điểm để đo khoảng cách. **Snap** bật hoặc tắt bắt điểm. **mm / mil** đổi đơn vị. Dùng **−**, **100%**, **+** để điều chỉnh tỉ lệ.

### 3.2. Smart Size

1. Trong footprint 2D, chọn **Smart Size** khi có dữ liệu hình học. **Tự động** bật hoặc ẩn các kích thước gợi ý. Chọn pad từ danh sách để xem kích thước và khoảng cách đến tâm pad gần nhất.
2. Đo thủ công bằng **ba lần nhấp**. Nhấp điểm đầu, điểm cuối rồi di chuột và nhấp để đặt đường kích thước. Di chuyển ra ngoài vùng đo để chọn phương ngang hoặc dọc. Sau điểm thứ hai, nhấn **Space** để khóa hoặc mở khóa hướng.
3. **Hoàn tác** hoặc **Ctrl+Z** hủy phép đo đang vẽ hoặc bỏ đường gần nhất. **Clear** xóa các đường đang xem. **Lưu đo** lưu tập đường đo hiện tại trên máy. **Tải đo** mở lại theo mã và dữ liệu hình học tương ứng. Tải lại có thể thay các đường chưa lưu.
4. Ví dụ kiểm tra bước chân điện trở, bật Snap rồi chọn tâm pad 1 và tâm pad 2. Khoảng cách tâm khác với khe hở giữa hai mép đồng.

### 3.3. Xem Altium và xuất hình

**Xem Altium** hoặc **Ctrl+M** tạo bản chuyển đổi tạm theo cấu hình đang áp dụng rồi đọc lại SchLib/PcbLib. **Thư viện → Xem bản trong Catalog** đọc bản đã nhập của mã đang chọn từ bộ thư viện chính. **EasyEDA** quay về nguồn.

- Đọc cảnh báo thiếu hoặc dư pad, liên kết footprint và danh sách footprint có bố trí pad giống nhau. Xem tọa độ X/Y, rộng × cao, lỗ, rãnh, khoảng cách và vòng đồng ước tính khi có.
- Nhấp hình để phóng lớn. Dùng **SYM.svg**, **FOOT.svg**, **FOOT.png** để xuất hình. **In / PDF** mở hộp thoại in, chọn máy in PDF để lưu. Các hình này phục vụ báo cáo. Muốn lấy thư viện CAD, dùng các nút tải riêng ở mục 5.
- Chọn **STEP 3D**, giữ **Shift** rồi nhấp hai điểm để đo. Khi có hai mặt phẳng phù hợp, xem thêm khoảng cách mặt. Nhập kích thước X/Y/Z theo datasheet, đơn vị mm, rồi bấm **Sai lệch**. Kết quả là kích thước bao lưới trừ số đã nhập.
- Gợi ý dịch XYZ lấy tâm dãy pad và mặt Z=0 làm mốc. Phần mềm chỉ hiển thị gợi ý. Kiểm tra hướng chân 1, độ nhô chân và mặt lắp trước khi chỉnh offset. Đường bao hay lưới STEP có thể bao gồm cả chân linh kiện.

<a id="chuan"></a>
## 4. Chuẩn hóa linh kiện

Chọn một mã và bấm **Chuẩn hóa…**. Dấu ✓ trên nút cho biết mã đang có cấu hình riêng.

| Thẻ | Thao tác |
|---|---|
| Symbol và tên | Chọn EasyEDA để giữ hình nguồn hoặc chọn mẫu R, C, C phân cực, L, D, LED. Các mẫu IC, Connector, Relay, BJT và MOSFET là khối chữ nhật giữ thông tin chân. Kiểm tra Designator như R?, C?, U?, khoảng chân, tên symbol và footprint. |
| Tham số | Sửa Comment và nhập mỗi dòng theo dạng `Tên = Giá trị`, ví dụ `Value = 10kΩ`. Giữ MPN và LCSC để truy xuất nguồn. Tránh trường trùng tên hay tên dành riêng. |
| Footprint và 3D | Chọn footprint EasyEDA, mẫu RES/CAP hoặc **Chọn PcbLib…** rồi chọn footprint nguồn. Đối chiếu số chân, pad, pitch, hướng và kích thước. Mẫu PcbLib dùng model nhúng. Với EasyEDA, **Chọn STEP…** để gắn model riêng, nhập X, Y, Z theo mm và góc quay Z theo độ. Xóa đường dẫn STEP để dùng lại nguồn. |

**Quy tắc đặt tên** — Vào **Linh kiện → Quy tắc chuẩn hóa**, chọn loại, đặt tên, khoảng chân 300 hoặc 400 mil và danh sách trường bắt buộc cách nhau bằng dấu phẩy. Trong hộp Chuẩn hóa, bấm **Gợi ý theo linh kiện** rồi kiểm tra lại. Với diode hoặc tụ phân cực, xác nhận chân anode hoặc chân dương theo datasheet trước khi áp dụng.

| Biến | Ý nghĩa |
|---|---|
| `{MPN}`, `{LCSC}` | Mã nhà sản xuất và mã LCSC |
| `{TYPE}`, `{PKG}` | Loại symbol và package |
| `{VALUE}`, `{MFR}` | Tham số Value và hãng |

Ví dụ, với thư viện thường, dùng `{TYPE}_{MPN}` cho symbol và `{PKG}` cho footprint nếu muốn kiểm tra khả năng dùng lại cùng tên. Thêm `_{LCSC}` vào tên footprint sẽ tạo tên riêng theo mã.

- **Áp dụng** lưu cấu hình của mã trên máy. Dùng **Xem Altium** để xem kết quả. Preview EasyEDA và Smart Size vẫn dùng hình nguồn.
- **Hủy** đóng hộp thoại mà không áp dụng chỉnh sửa. **Dùng bản gốc EasyEDA** bỏ cấu hình hiện hành của mã. **Linh kiện → Phiên bản mẫu** cho phép chọn lại bản cấu hình đã lưu và xác nhận phục hồi.
- Nếu tệp PcbLib mẫu hoặc STEP đã đổi, hãy chọn lại và áp dụng lại. Việc đổi cấu hình chỉ tác động đến các lần chuyển đổi tiếp theo. Linh kiện đã ghi trước đó vẫn giữ dữ liệu cũ.

<a id="nhap"></a>
## 5. Tải riêng và import vào SchLib/PcbLib

### Tải riêng

Chọn dòng kết quả, bấm **Tải SYM…** để lấy SchLib, **Tải FOOT…** để lấy PcbLib hoặc **Tải 3D…** để lấy STEP. Chọn tên tệp mới và thư mục lưu. Ứng dụng nhớ thư mục tải gần nhất. Nếu nút chưa sáng, đợi xác minh dữ liệu hoặc kiểm tra lại nguồn. Tránh chọn nhầm tệp thư viện tổng làm tên tệp tải riêng.

### Ghi vào thư viện đang quản lý

1. Mở **Thư viện đích** hoặc **Giao diện → Đường dẫn**. Ở SchLib và PcbLib, bấm **Chọn…** để trỏ đến tệp hiện có hoặc đặt tên tệp mới. Ví dụ `D:\CAD\Test\Lab.SchLib` và `D:\CAD\Test\Lab.PcbLib`.
2. Bấm **Save** ở từng dòng để nhớ đường dẫn. Catalog `Library_Catalog.db` nằm cạnh SchLib. Dùng **Thư viện → Lưu bộ đường dẫn** để đặt tên cho cả bộ. **Mở bộ đường dẫn** chuyển sang bộ đã lưu. Kiểm tra lại cả ba đường dẫn sau mỗi lần chuyển.
3. Chọn **Nếu trùng**. Xem bảng bên dưới. Dùng **Xem Altium** trước khi ghi.
4. Bấm **Import linh kiện đã chọn**. Kiểm tra mã, tệp đích và xác nhận. Nếu được hỏi tạo catalog, chỉ đồng ý sau khi kiểm tra đúng thư mục.
5. Dùng **Load / Xem**, chọn lại mã và mở **Thư viện → Xem bản trong Catalog**. Kiểm tra pin, footprint và STEP. Xem lại linh kiện trong Altium trước khi dùng cho PCB.

| Chế độ | Khi nào nên dùng |
|---|---|
| **skip** | Giữ đối tượng đã có và bổ sung phần còn thiếu khi phù hợp. Kiểm tra tên symbol, tên footprint và bản ghi LCSC. Nếu cùng tên nhưng pad không khớp khi dùng lại, dừng để kiểm tra. |
| **rename** | Tạo phiên bản riêng khi tên đã tồn tại, ví dụ hậu tố `_2`. Có thể sinh thêm cả symbol và footprint. |

Ở chế độ thường, hai MPN có thể tạo hai symbol dù hình giống nhau. Nếu mục tiêu là một symbol cho nhiều giá trị, dùng DbLib dưới đây.

<a id="db"></a>
## 6. Database Library dùng chung hình học

### 6.1. Thực hành với hai điện trở 0603

1. Tìm **C25804** rồi chọn dòng kết quả. Bấm **DbLib** hoặc **Thư viện → Database Library…**.
2. Chọn một thư mục trống, cố định, ví dụ `D:\CAD\DbLib-Test`. Mặc định ứng dụng đề xuất `Documents\EasyEDA2Altium\DbLib` trong hồ sơ người dùng. Dùng đường dẫn tuyệt đối và tránh dấu chấm phẩy hoặc dấu gạch đứng.
3. Kiểm tra **Mã LCSC**. Có thể nhập trực tiếp hoặc chọn linh kiện trên cửa sổ chính rồi bấm **Lấy mã chọn**. Để trống **Giá trị** và **Mã nội bộ** để lấy giá trị nguồn và mã đã đăng ký hoặc tự sinh. Nhập thủ công nếu thiếu Value.
4. Bật **Dùng lại Symbol**, **Dùng lại Footprint**, **Dùng lại STEP**. Lần đầu bỏ chọn **Chỉ thêm dòng** vì chưa có hình học.
5. Bấm **Đối chiếu trước khi ghi**. Đọc trạng thái tạo mới hoặc dùng lại, tên symbol, footprint, Value, Manufacturer Part, model và cảnh báo. Bấm **Ghi DbLib** rồi xác nhận. Chỉ bước này mới công bố bộ dữ liệu. Bước đối chiếu có thể tạo thư mục và tệp khóa.
6. Đổi sang **C21190**. Xóa giá trị hoặc mã nội bộ đã nhập tay cho linh kiện trước nếu có. Giữ ba tùy chọn dùng lại, bật **Chỉ thêm dòng**, đối chiếu rồi ghi. Nếu tùy chọn này báo thiếu đối tượng, kiểm tra khác biệt trước khi cho phép tạo mới.
7. Bấm **Mở thư mục**. Mở bảng Excel ở chế độ đọc để kiểm tra. Đóng Excel trước lần ghi tiếp theo.

Kết quả đã thử trong bộ mới, chưa có mã đăng ký hoặc cấu hình riêng. Mã nội bộ có thể khác nếu thư viện đã có dữ liệu.

| Part Number | LCSC Part | Manufacturer Part | Value | Library Ref | Footprint Ref |
|---|---|---|---|---|---|
| RES-00001 | C25804 | 0603WAF1002T5E | 10kΩ | RES | R0603 |
| RES-00002 | C21190 | 0603WAF1001T5E | 1kΩ | RES | R0603 |

Đọc lại bộ thử cho kết quả **2 dòng, 1 symbol, 1 footprint, 1 model nhúng**. Các thông số trong bảng là dữ liệu của lần thử. Đối chiếu lại datasheet nếu dùng cho sản xuất.

### 6.2. Hiểu các tùy chọn

- **Dùng lại Symbol** tìm mẫu tương thích trong chính bộ DbLib. Điện trở có tiền tố R và hai chân 1, 2 được dùng mẫu RES khi chưa có cấu hình riêng. Với linh kiện khác, kiểm tra thêm loại, cách vẽ và chân. Khác mẫu hoặc khác chân có thể sinh symbol riêng.
- **Dùng lại Footprint** so thông tin pad, hình vẽ và model. Cùng tên package chưa đủ. Khác hình học có thể tạo tên mới có hậu tố.
- **Dùng lại STEP** đi cùng footprint. Khi có model, ứng dụng kiểm tra nội dung model và vị trí, góc đặt. Bỏ chọn có thể tạo footprint riêng vì STEP nhúng trong PcbLib. Nếu báo thiếu STEP, cần xem lại nguồn.
- **Chỉ thêm dòng** yêu cầu có đủ symbol và footprint tương thích. Chế độ này chặn việc tạo mới hình học. Tắt khi chủ động muốn thêm loại mới.
- Mỗi mã LCSC và mã nội bộ chỉ được thêm một lần trong cùng bộ. Đổi tùy chọn hoặc sửa ô nhập sẽ khóa nút ghi đến khi đối chiếu lại. Nếu tệp vừa thay đổi, ứng dụng yêu cầu kiểm tra lại trước khi ghi.

### 6.3. Kết nối trong Altium Designer

| Tệp | Vai trò |
|---|---|
| **Workbench.DbLib** | Kết nối Excel và ánh xạ các trường cho Altium |
| **Parts.xlsx** | Sheet Parts, mỗi dòng là một mã thương mại |
| **Shared.SchLib** | Symbol dùng chung. Comment của symbol dùng tham số Value |
| **Shared.PcbLib** | Footprint và model nhúng |
| **workbench-index.json** | Chỉ mục, dữ liệu và dấu kiểm tra phục vụ lần ghi sau |

1. Trong Altium, chọn **File → Open** và mở **Workbench.DbLib**. Kiểm tra **Connected**, bảng **Parts$** và khóa **Part Number**.
2. Trong **Field Mappings**, kiểm tra Library Ref, Library Path, Footprint Ref và Footprint Path trỏ đến tên và tệp tương ứng. Kiểm tra thêm Value, Comment, Manufacturer Part và LCSC Part.
3. Mở panel **Components**. Trong menu của panel, mở **File-based Libraries Preferences** hoặc danh sách **Available File-based Libraries** tùy phiên bản. Vào **Installed → Install** rồi chọn **Workbench.DbLib**. Chọn thư viện và bảng Parts trong Components.
4. Thử đặt hai dòng vào schematic thử. Kiểm tra Comment/Value khác nhau, MPN đúng, footprint cùng R0603. Khi xuất BOM, kiểm tra hai mã nội bộ và hai MPN vẫn phân biệt. Nếu nhóm BOM bị gộp theo footprint, bổ sung Part Number hoặc Manufacturer Part vào tiêu chí nhóm.

Đã kiểm tra kết nối và khóa trên Altium 25.1.2. Bước đặt lên schematic và xuất BOM trong Altium là quy trình để bạn kiểm tra trên dự án thử. Tham khảo [Database Libraries của Altium](https://www.altium.com/documentation/altium-designer/components-libraries/database-libraries) và [cách thiết lập kết nối, ánh xạ](https://www.altium.com/documentation/altium-designer/components-libraries/database-libraries/creating-defining).

**Bảo toàn bộ DbLib** — Dữ liệu dùng đường dẫn tuyệt đối. Giữ nguyên thư mục, sao lưu cả bộ trước khi thay đổi và dùng Workbench để thêm mã. Tự sửa rồi lưu lại Excel, DbLib hoặc thư viện dùng chung có thể khiến lần ghi sau bị chặn do nội dung khác chỉ mục. Nếu cần bảng để chỉnh sửa, tạo bản sao riêng. Đừng xóa chỉ mục để bỏ qua cảnh báo. Không trỏ chức năng Import thường vào các tệp Shared.

<a id="khoiphuc"></a>
## 7. Catalog, kiểm tra thư viện và khôi phục

Các thao tác dưới đây dùng bộ đường dẫn **SchLib / PcbLib / Catalog trên cửa sổ chính**. Catalog SQLite khác với bảng Parts.xlsx của DbLib.

| Thao tác | Kết quả và lưu ý |
|---|---|
| **Load / Xem** | Mở danh sách linh kiện trong catalog. Nếu chưa có, ứng dụng có thể hỏi tạo từ SchLib. Kiểm tra đúng tệp trước khi đồng ý. |
| **Xuất Excel** cạnh Catalog | Lưu danh sách thư viện thành Excel. Bản xuất không tự đồng bộ ngược khi chỉnh trong Excel. |
| **Kiểm tra thư viện** hoặc **Thư viện → Kiểm tra toàn bộ** | Đọc các tệp để tìm tham số trùng, thiếu chân, pad dư, sai liên kết, model thiếu, footprint chưa liên kết hoặc giống bố trí pad và chênh lệch catalog. Không tự xóa đối tượng. |
| **Đồng bộ SchLib → Catalog** | Cập nhật dữ liệu catalog từ SchLib, đối chiếu PcbLib để lấy thông tin model. Dùng khi vừa sửa thư viện bên ngoài. |
| **Đồng bộ Manufacturer → SchLib** | Cập nhật trường Manufacturer theo bản ghi khớp mã LCSC. Chiều này chỉ hỗ trợ hãng. |
| **Lịch sử / khôi phục** | Xem phiên ghi của bộ đường dẫn hiện tại và đưa các tệp về trạng thái trước phiên được chọn. |

### Nếu vừa import nhầm

1. Dừng nhập lô nếu đang chạy. Đóng các tệp liên quan trong Altium và Excel. Sao lưu hiện trạng trước khi khôi phục.
2. Kiểm tra đúng bộ đường dẫn. Mở **Thư viện → Lịch sử / khôi phục**, tìm thời gian và nhãn thao tác. **committed** là phiên đã ghi, **pending** là phiên chưa hoàn tất, **rolled_back** là phiên đã hoàn tác.
3. Chọn phiên và đọc danh sách tệp sẽ khôi phục hoặc gỡ. Khôi phục phiên cũ có thể làm mất thay đổi sau phiên đó. Tệp chưa tồn tại trước phiên có thể bị gỡ. Chỉ xác nhận nếu đúng phạm vi.
4. Mở lại Catalog và chạy kiểm tra toàn bộ. Nếu báo tệp bị sửa ngoài ứng dụng, giữ lại bản sao, kiểm tra phiên đang mở và đối chiếu trước khi làm tiếp.

Bản sao nằm dưới `.workbench-revisions` cạnh thư viện. Mỗi lần ghi có thể cần dung lượng gần bằng cả bộ. Không xóa thư mục này trong lúc ghi hoặc khi có phiên pending. Với DbLib, sao lưu và phục hồi đồng bộ cả bộ riêng ở mục 6. Menu lịch sử của bộ chính không chọn trực tiếp bộ DbLib.

<a id="bom"></a>
## 8. Tính BOM, xuất báo giá và nhập lô

1. Mở **BOM / Lô** hoặc **Thư viện → Nhập và tính BOM**. Dán dữ liệu vào vùng trên, mỗi dòng gồm mã và số lượng. Ví dụ sau là dữ liệu để tập tính giá.

```text
LCSC Qty
C25804 1000
C21190 500
C2887273 20
```

2. Hoặc bấm **Đọc Excel A:B** và chọn `.xlsx`. Trên sheet đang hoạt động, cột A là mã LCSC hoặc MPN, cột B là số lượng nguyên dương. Dòng tiêu đề nên dùng **LCSC** hoặc **MPN** ở A1. Bỏ trống số lượng sẽ được hiểu là 1. Kiểm tra cả các ô bằng 0 trước khi tải vì trình đọc Excel có thể thay 0 bằng 1.
3. Bấm **Tính BOM**. Mã trùng được cộng số lượng. MPN cần khớp chính xác và duy nhất, nếu có nhiều kết quả hãy thay bằng mã LCSC. Đọc mã nội bộ, tình trạng duyệt, số lượng, tồn kho, đơn giá theo bậc và thành tiền từng dòng.
4. Kiểm tra số dòng **Thiếu giá**, **Thiếu hàng**. Tổng USD chỉ cộng các dòng có báo giá JLCPCB. Chưa tính vận chuyển, thuế và chi phí khác. **Xuất Excel** trong cửa sổ này lưu bảng BOM vừa tính. Sau khi sửa đầu vào hãy tính lại.
5. Nếu muốn ghi thư viện, kiểm tra bộ đích và **skip / rename** trên cửa sổ chính, nhấn **Import lô** rồi xác nhận. Từng mã được xử lý riêng. Xem nhật ký kết quả để biết mã thành công, bỏ qua hoặc lỗi. Mã **Cấm dùng** bị chặn.
6. **Dừng** yêu cầu dừng giữa các mã. Mã đang xử lý có thể hoàn tất. Các mã đã ghi vẫn được giữ. Dùng lịch sử nếu cần hoàn tác. Bản 2.1 nhập DbLib từng mã qua cửa sổ DbLib.

<a id="quyen"></a>
## 9. Mã nội bộ, phê duyệt và quyền người dùng

Chọn linh kiện → **Linh kiện → Mã nội bộ / duyệt**. Nhập mã nội bộ duy nhất, chọn **Chờ duyệt**, **Đã duyệt**, **Hạn chế** hoặc **Cấm dùng**, ghi căn cứ hoặc phiên bản rồi bấm **Áp dụng**. Trạng thái **Đã duyệt** cần mã nội bộ. Mở **Danh sách đã duyệt** để tra lại. Mã **Hạn chế** cần người sử dụng kiểm tra điều kiện áp dụng. Workbench chặn mã **Cấm dùng** ở các luồng Import, Import lô và Ghi DbLib.

**Trợ giúp → Quyền phiên hiện tại** hiển thị vai trò. Nếu cần phân vai, quản trị viên tạo `%ProgramData%\EasyEDA2Altium\roles.json` với tên tài khoản Windows dạng miền hoặc tên máy và tên người dùng viết thường. Trong JSON, dùng hai dấu gạch chéo ngược. Ví dụ minh họa, thay bằng tài khoản thực trước khi dùng.

```json
{
  "domain\\admin": "owner",
  "domain\\reviewer": "approver",
  "domain\\engineer": "editor",
  "domain\\reader": "viewer"
}
```

| Vai trò | Thao tác được kiểm soát trong giao diện |
|---|---|
| owner, approver | Ghi thư viện, đồng bộ, khôi phục và duyệt |
| editor | Ghi thư viện, đồng bộ, khôi phục |
| viewer | Xem và tra cứu, bị chặn ở các thao tác ghi nêu trên |

Mở lại ứng dụng sau khi thay đổi. Khi thiếu tệp, vai trò mặc định là owner. Khi có tệp nhưng không đọc được hoặc không có tài khoản tương ứng, ứng dụng dùng viewer. Đây là kiểm soát trong giao diện. Tệp tải riêng, truy cập trực tiếp, CLI và phần mềm khác cần quản lý quyền Windows riêng. Hồ sơ duyệt lưu trên máy, chưa có máy chủ đồng bộ giữa các máy.

<a id="ui"></a>
## 10. Giao diện, phím tắt và dòng lệnh

- **Giao diện → Sáng / tối** đổi chủ đề. **Đường dẫn** thu gọn hoặc mở rộng phần chọn thư viện. Kéo thanh phân cách để đổi chiều cao danh sách. Đóng ứng dụng bình thường để lưu bố cục.
- **Giao diện → Cột hiển thị** chọn Hiện hoặc Ẩn cho từng cột, giữ ít nhất một cột. Kéo mép tiêu đề để đổi độ rộng, nhấp tiêu đề để đảo chiều sắp xếp trang đang xem.
- **Giao diện → Khôi phục Preview** khởi tạo lại khung CAD. **Trợ giúp → Kiểm tra phiên bản GitHub** tra bản phát hành mới nhất. Commit trên nhánh riêng có thể chưa có Release. **Trợ giúp → Xuất log** sao chép nhật ký hiện có ra tệp do bạn chọn.

| Phạm vi | Phím | Tác dụng |
|---|---|---|
| Cửa sổ chính | Ctrl+F, Enter | Đưa con trỏ vào ô tìm, chạy tìm kiếm |
| Cửa sổ chính | Ctrl+M | Xem bản chuyển đổi Altium tạm |
| Preview EasyEDA | 2 / 3 | Chuyển 2D / 3D khi có model |
| Preview 2D | M | Mở Measure |
| Preview 3D | C / P | Đổi độ trong suốt linh kiện / PCB |
| Đo footprint | Delete hoặc Backspace | Xóa phép đo trong khung đang mở |
| Smart Size | Space, Ctrl+Z | Khóa hướng sau điểm thứ hai, hoàn tác |
| Xem Altium → STEP 3D | Shift + nhấp hai điểm | Đo trên lưới 3D |

Nếu phím trong Preview không hoạt động, nhấp vào khung CAD để chuyển tiêu điểm khỏi ô tìm kiếm.

### Khởi động với mã có sẵn

```powershell
.\release\EasyEDA2Altium-2.1-Beta.exe --preview C25804
```

### Import bằng dòng lệnh từ mã nguồn

Lệnh dưới đây **ghi tệp thật** bằng trình import cơ bản, xuất kết quả JSON và dùng bộ đường dẫn chỉ định. Chỉ chạy với thư mục thử có quyền ghi. Luồng này không dùng profile, phê duyệt hay cửa sổ xác nhận DbLib của Workbench.

```powershell
New-Item -ItemType Directory -Force .\demo
.\.venv\Scripts\python.exe app.py --query C25804 --schlib .\demo\Lab.SchLib --pcblib .\demo\Lab.PcbLib --catalog .\demo\Library_Catalog.db --duplicate skip
```

Thay `skip` bằng `rename` để tạo phiên bản trùng tên. Thêm `--no-3d` để bỏ qua model 3D.

<a id="loi"></a>
## 11. Xử lý lỗi thường gặp

| Hiện tượng | Cách kiểm tra |
|---|---|
| Mở ứng dụng nhưng thiếu DbLib hoặc Smart Size | Kiểm tra đúng EXE 2.1, mở menu Thư viện nếu thanh công cụ hẹp. Smart Size cần footprint có dữ liệu hình học. |
| Không thấy kết quả hoặc tìm lâu | Thử mã chính xác, bỏ lọc tồn, xóa bộ lọc, chọn Tất cả rồi Thử lại. Kiểm tra Internet và trạng thái Cache. |
| Preview trắng, không hiện 3D | Thử Khôi phục Preview, kiểm tra WebView2 Runtime và thử mã có STEP. Tải riêng STEP để phân biệt thiếu model với lỗi hiển thị. |
| Tên trùng nhưng pad khác | So kích thước, pitch, lỗ, pad và chân 1. Nếu cần giữ cả hai, dùng rename trong thư viện thường hoặc tắt Chỉ thêm dòng và đối chiếu lại trong DbLib. |
| Báo thiếu pad hoặc pad dư | Kiểm tra chân EP, NC, pad cơ khí, chân lặp và cách đánh số theo datasheet. Không đổi số chân để ép qua kiểm tra. |
| Tệp bị khóa, phiên pending | Đóng ứng dụng khác đang ghi. Kiểm tra thư mục có quyền ghi, dung lượng trống và lịch sử. Đừng tự xóa tệp journal, WAL hoặc bản sao lưu để ép ghi. |
| DbLib không Connected | Mở đúng Workbench.DbLib, kiểm tra ACE 64-bit, đường dẫn tuyệt đối đến Parts.xlsx, sheet Parts và khóa Part Number. Nếu vừa di chuyển bộ thư viện, thử đưa về vị trí ban đầu. |
| Không bấm được Ghi DbLib | Kiểm tra mã LCSC, Value, mã nội bộ và quyền phiên. Bấm Đối chiếu trước khi ghi sau mỗi thay đổi. Lần đầu bỏ Chỉ thêm dòng. |
| DbLib báo sửa ngoài Workbench | Giữ bản hiện tại, sao lưu thư mục và kiểm tra đủ 5 tệp cùng phiên. Khôi phục nguyên bộ từ bản sao nhất quán hoặc tạo bộ thử mới ở thư mục khác. |
| Báo lỗi khi đọc SchLib cũ, ví dụ duplicate field LOCATION.X_FRAC | Giữ bản gốc, thử đọc bản sao, ghi lại mã và thao tác phát sinh. Xuất log để xác định lỗi thuộc tệp nguồn hay quá trình chuyển đổi. |

Dữ liệu làm việc nằm tại `%LOCALAPPDATA%\EasyEDA2Altium\Workbench`. **workspace.db** lưu tùy chọn, lịch sử, bộ nhớ đệm, cấu hình chuẩn hóa và số đo. **workbench.log** lưu thông tin chẩn đoán. Trước khi gửi log cho người khác, kiểm tra và che đường dẫn, tên tài khoản hoặc mã nội bộ nhạy cảm.
