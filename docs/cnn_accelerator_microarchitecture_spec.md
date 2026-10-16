# Microarchitecture Specification — Conv2D Accelerator Core (CONVX)

**Version:** 2.1
**Loại tài liệu:** Microarchitecture Spec
**Trạng thái:** Sẵn sàng để code `control_fsm.v` — module duy nhất còn lại ghép nối toàn bộ datapath trước `conv_accel_top.v`. Các mục còn mở được đánh dấu ở mục 10.

---

## Cách dùng tài liệu này

Tài liệu này mô tả kiến trúc ở mức đủ chi tiết để viết RTL trực tiếp: port list, register map, công thức địa chỉ bộ nhớ, bảng trạng thái FSM, cơ chế đồng bộ pipeline và một ví dụ cycle-by-cycle. Thứ tự code RTL khuyến nghị (bottom-up):

1. `pe.v` → `pe_array.v` → `adder_tree.v`
2. `accumulator_bank.v`
3. `post_proc.v`
4. `line_buffer.v`, `weight_mem.v`, `bias_mem.v`
5. `cfg_reg_block.v`, `output_fifo.v`
6. `control_fsm.v` (ghép tất cả lại)
7. `conv_accel_top.v`

Ánh xạ giữa từng file RTL và mục spec tương ứng nằm ở mục 9.

---

## 1. Tổng quan & Phạm vi (Scope)

CONVX là một accelerator thực hiện phép **Conv2D lượng tử hóa INT8** cho một layer tại một thời điểm, bao gồm chuỗi xử lý: `MAC → Bias Add → ReLU → Requantize`.

### 1.1 Bảng phạm vi hỗ trợ (Scope Lock)

| Thông số | Giá trị hỗ trợ |
|---|---|
| Kernel size (K) | 1×1, 3×3, 5×5 |
| Stride | 1, 2 |
| Padding mode | `VALID` (không pad), `SAME` (zero-pad giữ nguyên kích thước output theo stride) |
| Input channels (Cin) | 1 – 32 |
| Output channels (Cout) | 1 – 32 |
| Feature map H/W | 1 – 256 |
| Data type input/weight | INT8 (signed, 2's complement) |
| Data type accumulator | INT32 (signed) |
| Data type bias | INT32 (signed) |
| Data type output | INT8 (signed, sau requantize + saturate) |

Mọi giá trị ngoài phạm vi trên coi là **không được định nghĩa hành vi** (out of scope cho bản spec này).

---

## 2. Kiến trúc tổng thể

```
                        ┌────────────────────────────┐
   cfg_* ──────────────▶│      Config Reg Block       │
                        └──────────────┬─────────────┘
                                       │ (kernel_size, stride, pad_mode,
                                       │  Cin, Cout, H, W, requant_shift)
                                       ▼
 wload_* ──────────▶┌───────────┐    ┌───────────────────────────┐
                    │ Weight Mem │◀───┤                             │
 bload_* ──────────▶│ + Bias Mem │    │                             │
                    └─────┬──────┘    │      Control FSM           │
                          │           │  (phát 1 tap/cycle, trễ     │
 in_valid/in_ready/  ┌────▼──────┐    │   khớp bằng shift register) │
 in_data ───────────▶│Line Buffer│◀───┤                             │
                    └─────┬──────┘    └──────────┬──────────────────┘
                          │                      │ điều khiển (rd_en, tag)
                          ▼                      ▼
                    ┌─────────────────────────────────┐
                    │  PE Array (1 cyc) → Adder Tree    │
                    │       (3 cyc, pipeline)           │
                    └─────────────┬───────────────────┘
                                  ▼  (tree_in, + first_in/last_in trễ khớp)
                    ┌─────────────────────┐
                    │  Accumulator Bank    │
                    │  (1 cyc khi last_in) │
                    └─────────────┬───────┘
                                  ▼  (+ bias trễ khớp)
                    ┌─────────────────────┐
                    │ Post-Proc: +Bias →   │
                    │ ReLU → Requant/Sat    │
                    │   (pipeline 3 cyc)    │
                    └─────────────┬───────┘
                                  ▼
                    ┌─────────────────────┐
 out_valid/out_ready│   Output FIFO/Writer │
 out_data ◀─────────┤  (đệm hấp thụ        │
                    │   backpressure)       │
                    └─────────────────────┘
```

### 2.1 Nguyên lý dataflow

- **Output-Stationary (OS) thuần túy**: accumulator (ứng với 1 vị trí output tại pixel×cout_tile) tích lũy kết quả trong suốt vòng lặp kernel taps + cin_tiles. Weight và activation được đọc mới hoàn toàn ở mỗi tap và không được giữ lại để tái sử dụng qua các tap kế tiếp — thiết kế **không** có yếu tố weight-stationary.
- **Streaming theo từng pixel** (không tile theo không gian): line buffer chỉ giữ K dòng gần nhất, không cần buffer toàn bộ feature map.
- **Streaming theo từng tap ở mức pipeline**: datapath tính toán (`pe_array`→`adder_tree`→`accumulator_bank`→`post_processing`) là một **pipeline tuyến tính, không rẽ nhánh**. FSM phát `rd_en` cho 1 tap mới **mỗi cycle liên tục** (trừ khi bị stall — mục 5.10.3); kết quả của mỗi tap trồi ra ở cuối pipeline theo đúng thứ tự đã phát vào (in-order), sau một độ trễ cố định (mục 2.3). Vì pipeline không rẽ nhánh/không re-order, việc đồng bộ cờ điều khiển (`first_in`, `last_in`, bias select) với dữ liệu chỉ cần **shift register trễ cố định**, không cần cơ chế tag/ID.

### 2.2 Vòng lặp tính toán (thứ tự logic của các tap)

```
for oy in [0, out_height):
  for ox in [0, out_width):
    for cout_tile in [0, num_cout_tiles):
      reset acc[0..COUT_TILE-1] = 0
      for ky in [0, kernel_size):
        for kx in [0, kernel_size):
          for cin_tile in [0, num_cin_tiles):
            # đọc CIN_TILE input activations tại (oy*stride+ky-pad, ox*stride+kx-pad)
            # đọc khối weight CIN_TILE x COUT_TILE tại (cout_tile, ky, kx, cin_tile)
            # PE array: product[i][j] = act[i] * weight[i][j]
            # adder tree: partial_sum[j] = Σ_i product[i][j]
            acc[j] += partial_sum[j]   # với mọi j trong COUT_TILE
      # post-process
      for j in [0, COUT_TILE):
        out[j] = saturate_int8( relu( acc[j] + bias[cout_tile*COUT_TILE + j] ) >> requant_shift )
      push out[] ra output interface (chỉ các lane hợp lệ nếu là group cuối)
```

Vòng lặp trên mô tả **thứ tự logic** các tap được phát ra, không phải tốc độ xử lý tại từng khâu. FSM phát địa chỉ tap mới mỗi cycle theo đúng thứ tự này (bước nhảy trong cùng `cin_tile→kx→ky` xảy ra mỗi cycle); "reset acc=0" và "push out[]" được thực hiện gián tiếp qua cờ `first_in`/`last_in` đi kèm dữ liệu khi nó thực sự đến `accumulator_bank`, sau một độ trễ cố định so với lúc tap được phát (mục 2.3, mục 5.10).

### 2.3 Ngân sách độ trễ pipeline (Pipeline Latency Budget)

| Chặng | Module | Latency (valid_in → valid_out) | Cộng dồn từ lúc phát tap (T) |
|---|---|---|---|
| Đọc activation | `line_buffer` (`rd_en`→`rd_valid`) | 1 cycle | T+1 |
| Đọc weight | `weight_mem` (`rd_en`→`rd_valid`) | 1 cycle | T+1 |
| Nhân | `pe_array` | 1 cycle | T+2 |
| Cộng dồn CIN_TILE | `adder_tree` | 3 cycle (pipeline 3 tầng) | T+5 |
| Tích lũy accumulator | `accumulator_bank` (khi `last_in`, tức tap cuối của group) | 1 cycle | T+6 |
| Post-process | `post_processing` (bias→relu→requant, pipeline 3 tầng) | 3 cycle | T+9 |

- **`PIPE_DELAY_TREE = 5`**: độ trễ từ lúc `rd_en` phát cho 1 tap đến lúc kết quả tap đó tới `accumulator_bank.valid_in`/`tree_in`. Đây là độ sâu shift register cần dùng để trễ khớp `first_in`/`last_in`.
- **`PIPE_DELAY_TOTAL = 9`**: độ trễ từ lúc `rd_en` phát cho **tap cuối cùng của 1 group** đến lúc `post_processing.valid_out`/`quant_out` sẵn sàng.

Vì toàn bộ datapath tính toán là pipeline tuyến tính không rẽ nhánh, thứ tự tap được bảo toàn tuyệt đối (in-order).

---

## 3. Tham số hóa (Parameterization)

### 3.1 Compile-time parameters (Verilog `parameter`)

| Tên | Giá trị mặc định | Ý nghĩa |
|---|---|---|
| `CIN_TILE` | 8 | Số input channel xử lý song song (số hàng PE array) |
| `COUT_TILE` | 8 | Số output channel xử lý song song (số cột PE array) |
| `K_MAX` | 5 | Kernel size lớn nhất hỗ trợ |
| `ACT_WIDTH` | 8 | Bit width activation/weight |
| `ACC_WIDTH` | 32 | Bit width accumulator |
| `MAX_CIN` | 32 | Input channel tối đa |
| `MAX_COUT` | 32 | Output channel tối đa |
| `MAX_DIM` | 256 | H/W tối đa (→ counter 10 bit) |
| `PIPE_DELAY_TREE` | 5 | Độ trễ cố định tap→`tree_in` hợp lệ tại accumulator (mục 2.3), dùng để định kích thước shift register tag trong `control_fsm.v` |
| `OFIFO_DEPTH` | 16 | Độ sâu Output FIFO, đủ hấp thụ `PIPE_DELAY_TOTAL` + margin phản ứng backpressure (mục 7) |

### 3.2 Runtime-configurable (qua register interface, xem mục 6.1)

`kernel_size`, `stride`, `pad_mode`, `in_channels`, `out_channels`, `in_height`, `in_width`, `requant_shift`.

### 3.3 Giá trị dẫn xuất (tính 1 lần khi config, lưu vào thanh ghi nội bộ)

```
num_cin_tiles  = ceil(in_channels  / CIN_TILE)
num_cout_tiles = ceil(out_channels / COUT_TILE)

# VALID:
out_h = floor((in_height - kernel_size) / stride) + 1
out_w = floor((in_width  - kernel_size) / stride) + 1

# SAME:
out_h = ceil(in_height / stride)
out_w = ceil(in_width  / stride)
pad_total_h = max((out_h - 1) * stride + kernel_size - in_height, 0)
pad_total_w = max((out_w - 1) * stride + kernel_size - in_width, 0)
pad_top  = pad_total_h / 2   (floor)
pad_left = pad_total_w / 2   (floor)
```

---

## 4. Định dạng dữ liệu (Data Types & Numeric Formats)

| Tín hiệu | Width | Format | Range |
|---|---|---|---|
| Input activation | 8 bit | INT8 signed | [-128, 127] |
| Weight | 8 bit | INT8 signed | [-128, 127] |
| PE product | 16 bit | INT16 signed | [-16384, 16384] |
| Adder tree sum (1 tap, CIN_TILE lanes) | 20 bit | INT20 signed | đủ cho CIN_TILE=8 × max product |
| Accumulator | 32 bit | INT32 signed | đủ cho K_MAX²×MAX_CIN = 25×32 = 800 MAC tối đa |
| Bias | 32 bit | INT32 signed | theo layer |
| Output (sau requant) | 8 bit | INT8 signed | [-128, 127] |

**Công thức requantize:**
```
sum      = acc + bias                       # INT32
relu_out = (sum < 0) ? 0 : sum               # INT32, không âm
shifted  = relu_out >> requant_shift         # logical shift (relu_out không âm)
out_i8   = (shifted > 127) ? 127 : shifted[7:0]
```

---

## 5. Đặc tả module

### 5.1 Config Register Block

Giao diện ghi/đọc đơn giản kiểu APB-lite: `cfg_addr[7:0]`, `cfg_wdata[31:0]`, `cfg_wen`, `cfg_rdata[31:0]`, `cfg_ren`.

| Địa chỉ | Tên | Bit field | Access | Mô tả |
|---|---|---|---|---|
| 0x00 | CTRL | [0]=START, [1]=SOFT_RESET | W | Ghi 1 vào START để bắt đầu (tự clear) |
| 0x04 | STATUS | [0]=BUSY, [1]=DONE, [2]=ERROR | R | DONE giữ nguyên đến lần START kế |
| 0x08 | LAYER_CFG0 | [2:0]=kernel_size, [4:3]=stride, [5]=pad_mode | RW | pad_mode: 0=VALID, 1=SAME |
| 0x0C | LAYER_CFG1 | [7:0]=in_channels, [15:8]=out_channels | RW | |
| 0x10 | LAYER_CFG2 | [9:0]=in_height, [19:10]=in_width | RW | |
| 0x14 | REQUANT_CFG | [4:0]=requant_shift | RW | |

**Hành vi ERROR:** tổ hợp liên tục từ các thanh ghi hiện tại, set khi bất kỳ điều kiện nào sau đúng:
- `kernel_size ∉ {1,3,5}`
- `stride ∉ {1,2}`
- `in_channels == 0` hoặc `in_channels > MAX_CIN`
- `out_channels == 0` hoặc `out_channels > MAX_COUT`
- `in_height == 0` hoặc `in_height > MAX_DIM`
- `in_width == 0` hoặc `in_width > MAX_DIM`

Khi ERROR=1, write `START` không tạo xung `frame_start` (gate bởi `wen && addr==CTRL && wdata[0] && !cfg_error`), nên FSM không chuyển sang `S_CALC_DERIVED`/`LOAD_WEIGHT`.

**`SOFT_RESET` giữa chừng pipeline:** `SOFT_RESET` chỉ được phép ghi có hiệu lực khi `STATUS.BUSY=0`. Nếu ghi trong lúc `BUSY=1` (có tap đang in-flight trong pipeline), FSM **bỏ qua** bit này cho đến khi vào state `S_DRAIN`/`S_DONE` (mục 5.10) — tránh dữ liệu cũ của layer đang chạy lẫn vào accumulator/output FIFO của lần chạy sau.

### 5.2 Weight Memory & Loader

- **Tổ chức bộ nhớ:** 1 word = toàn bộ khối trọng số CIN_TILE×COUT_TILE cho **một** tap `(cout_tile, ky, kx, cin_tile)`.
- **Word width** = `CIN_TILE × COUT_TILE × ACT_WIDTH` = 8×8×8 = **512 bit**.
- **Depth** = `(MAX_COUT/COUT_TILE) × K_MAX² × (MAX_CIN/CIN_TILE)` = 4×25×4 = **400 word**.
- **Công thức địa chỉ** (dùng chung cho cả load lẫn compute):
  ```
  weight_addr = ((cout_tile_idx * kernel_size + ky) * kernel_size + kx) * num_cin_tiles + cin_tile_idx
  ```
- **Đọc latency:** `rd_en` → `rd_valid` = 1 cycle.
- **Giao diện nạp:** `wload_valid`, `wload_ready`, `wload_data[511:0]`, `wload_last`. Thứ tự: vòng ngoài `cout_tile` → `ky` → `kx` → `cin_tile` (vòng trong cùng), packing `wload_data[(cin_local*COUT_TILE+cout_local)*8 +: 8]`.
- **Zero-padding kênh:** nếu `in_channels`/`out_channels` không chia hết `CIN_TILE`/`COUT_TILE`, phần mềm phải zero-pad tensor trọng số ở các lane dư trước khi nạp.
- **`frame_start`:** reset con trỏ ghi nội bộ về 0, latch `cfg_kernel_size`/`cfg_num_cin_tiles` dùng cho công thức địa chỉ lúc đọc.

### 5.3 Bias Memory

- **Depth** = `MAX_COUT` = 32 phần tử, mỗi phần tử 32-bit — tổng 1Kbit, đủ nhỏ để lưu dưới dạng **register array tổ hợp**, không cần infer BRAM.
- **Giao diện nạp:** `bload_valid`, `bload_ready`, `bload_data[31:0]`, `bload_last`. Mỗi cycle nhận **1 giá trị bias scalar** (khác với weight: không có bước đóng gói nhiều giá trị thành 1 word), ghi tuần tự vào `bias_reg[wr_ptr]`, tăng `wr_ptr`, nạp theo thứ tự `cout` index 0→out_channels-1. `frame_start` reset `wr_ptr` về 0.
- **Giao diện đọc:** `rd_en`, `rd_base[ADDR_W-1:0]` → `rd_valid`, `rd_bias[COUT_TILE-1:0]` (COUT_TILE=8 giá trị bias liền kề, ứng với `rd_base .. rd_base+COUT_TILE-1`).
  - **Công thức địa chỉ đọc:** `rd_base = cout_tile_cnt * COUT_TILE` được tính **bên ngoài module, tại `control_fsm`** (vì `COUT_TILE` là hằng số compile-time nên phép nhân này chỉ là shift). `bias_mem` chỉ nhận thẳng `rd_base` đã tính sẵn và đọc 8 phần tử `bias_reg[rd_base+0 .. rd_base+7]` song song bằng mux tổ hợp — cộng với hằng số generate-time (0..7), không có rủi ro critical path kiểu nhân runtime như ở `weight_mem`.
  - **Latency đọc = 1 cycle**: mux 8-way tổ hợp từ `bias_reg[]`, chốt kết quả vào `rd_bias`/`rd_valid` ở 1 tầng flop — cùng kiểu latency với `weight_mem`/`line_buffer` để tương thích delay-matching trong `control_fsm`.
  - **Zero-padding kênh:** nếu `out_channels` không chia hết `COUT_TILE`, phần mềm phải zero-pad bias ở các lane dư trước khi nạp, giống nguyên tắc weight.
- **Tần suất phát `rd_en`:** chỉ cần phát **1 lần khi group `(oy,ox,cout_tile)` bắt đầu** (tại tap đầu tiên của group, `ky=kx=cin_tile=0`), không phải mỗi tap — bias không đổi trong suốt 1 group. Kết quả đọc được giữ/trễ thêm trong `control_fsm` (shift register riêng, ngắn hơn `PIPE_DELAY_TREE`) để tới đúng cycle `post_processing.valid_in` cần dùng (mục 5.10.4).

### 5.4 Line Buffer (Input)

- Gồm **K_MAX** row-buffer riêng biệt (circular buffer theo `ky`), mỗi row-buffer: depth = `MAX_DIM` (256), width = `MAX_CIN × ACT_WIDTH` = 256 bit (toàn bộ channel của 1 pixel/word).
- **Giao diện nạp:** `in_valid`, `in_ready`, `in_data[255:0]` — mỗi cycle nhận 1 pixel (tất cả channel), producer gửi đúng thứ tự raster (row-major), zero-pad các channel lane vượt `in_channels`.
- **Đọc latency:** `rd_en` → `rd_valid` = 1 cycle. Tại tap `(ky, kx, cin_tile)`, đọc row buffer tương ứng `ky`, cột `ox*stride+kx-pad_left`, lấy slice `CIN_TILE` channel.
- **Xử lý padding:** trước khi đọc, kiểm tra `row_idx`/`col_idx` nằm ngoài biên ảnh (`is_pad`) → toàn bộ CIN_TILE lane activation = 0.
- **Throttle nạp input:** module theo dõi số dòng đã nạp đủ cho `oy` hiện tại qua tín hiệu nội bộ `win_ready` (tương đương `wbuf_in_ready` ở port), dùng cho hai việc:
  1. Xuất ra ngoài cho `control_fsm` gate `rd_en` theo mục 5.10.3 (không phát tap đầu group mới khi dòng cần đọc chưa nạp đủ).
  2. Gate trực tiếp `in_ready = !win_ready`: module **ngừng nhận pixel mới trong lúc cửa sổ đọc cho `oy` hiện tại đã sẵn sàng**, chỉ nhận lại khi `oy` tăng và cần thêm dòng mới.

  Nói cách khác, input và compute không overlap hoàn toàn khi window đã đủ dữ liệu cho `oy` hiện tại — producer phía trên cần tôn trọng việc `in_ready` có thể xuống 0 trong lúc FSM đang xử lý các tap của `oy` hiện tại, không chỉ lúc buffer vật lý đầy.

### 5.5 PE Array

- Kích thước: `CIN_TILE × COUT_TILE` = 8×8 = 64 PE.
- Mỗi PE: 1 thanh ghi weight, 1 bộ nhân 8×8→16 bit signed, pipeline 1 tầng (`valid_in`→`valid_out` = 1 cycle).
  ```
  product[i][j] = act[i] * weight[i][j]     # i = 0..CIN_TILE-1, j = 0..COUT_TILE-1
  ```
- **Wiring:** `act[i]` broadcast theo hàng `i` cho toàn bộ COUT_TILE cột; `weight[i][j]` chỉ dùng trong đúng 1 cycle MAC của tap đó, không giữ lại cho tap kế tiếp.

### 5.6 Adder Tree

- Với mỗi cột `j`, cộng dồn `CIN_TILE` product thành 1 giá trị, pipeline **3 tầng** (`valid_in`→`valid_out` = 3 cycle): `stg1_sum` (4 cặp cộng) → `stg2_sum` (2 cặp cộng) → `tree_out` (1 cặp cộng).
- Output width = 20 bit signed.
- **Ràng buộc hiện tại:** phần cộng cây được viết cố định cho `CIN_TILE=8` (8 nhánh cộng vào 4→2→1). Nếu cần đổi `CIN_TILE` sang giá trị khác 8, logic cộng phải được viết lại theo `generate`/`for` thực sự parametric thay vì liệt kê tay từng nhánh.

### 5.7 Accumulator Bank

- `COUT_TILE` thanh ghi 32-bit signed.
- Mỗi cycle có `valid_in=1`: `acc_reg[j] <= (first_in ? 0 : acc_reg[j]) + tree_in[j]` — `first_in=1` nghĩa là tap đầu tiên của group (không cộng dồn giá trị cũ).
- Khi `valid_in && last_in` (tap cuối của group): chốt `acc_out[j]` và `valid_out=1` ở cycle kế tiếp.
- **Input `first_in`/`last_in` phải là cờ đã trễ đúng `PIPE_DELAY_TREE=5` cycle** so với lúc tap tương ứng được phát ở `control_fsm` — vì chúng phải đi kèm đồng bộ với `tree_in` (= `adder_tree.tree_out`) của cùng tap đó (mục 5.10.4).

### 5.8 Post-Processing Unit

Pipeline 3 tầng, áp dụng song song cho COUT_TILE lane, `valid_in` được kích hoạt bởi `accumulator_bank.valid_out` (pulse 1 cycle mỗi group):

| Stage | Phép toán |
|---|---|
| 1. ADD_BIAS | `sum[j] = acc[j] + bias[cout_tile*COUT_TILE+j]` |
| 2. RELU | `relu_out[j] = (sum[j] < 0) ? 0 : sum[j]` |
| 3. REQUANT_SAT | `out[j] = (relu_out[j]>>requant_shift > 127) ? 127 : (relu_out[j]>>requant_shift)[7:0]` |

**Yêu cầu:** `bias[COUT_TILE-1:0]` đưa vào module này phải sẵn sàng đúng cycle `accumulator_bank.valid_out` pulse lên — đọc từ `bias_mem` (mục 5.3) và trễ khớp trong `control_fsm`.

### 5.9 Output FIFO/Writer

- Đóng gói `COUT_TILE` giá trị INT8 thành `out_data[63:0]`.
- Giao thức `out_valid`/`out_ready` chuẩn AXI-Stream: giữ `out_valid=1` và `out_data` ổn định cho đến khi `out_ready=1` được lấy.
- **Group cuối không đủ COUT_TILE:** `out_valid_mask[COUT_TILE-1:0]` đánh dấu lane nào hợp lệ, dựa trên `valid_count = out_channels - cout_tile_idx*COUT_TILE` khi `valid_count < COUT_TILE`.
- **Buffer nội bộ bắt buộc:** vì datapath tính toán phía trước (`pe_array`→...→`post_processing`) không có đường `ready` ngược (chỉ chạy theo `valid_in`, không có khả năng tự stall giữa chừng), module này phải có FIFO nội bộ depth ≥ `OFIFO_DEPTH` để hấp thụ backpressure khi `out_ready=0`. Khi FIFO gần đầy, phát cờ `ofifo_almost_full` ra `control_fsm` để dừng phát tap mới trước khi FIFO thật sự đầy (mục 5.10.3, mục 7).
- **Ngưỡng `ofifo_almost_full`:** `ALMOST_FULL_THRESH = OFIFO_DEPTH - PIPE_DELAY_TOTAL` (= 16-9 = 7 với default); `ofifo_almost_full = (count >= ALMOST_FULL_THRESH)`, với `count` là bộ đếm entry đang dùng (nguồn sự thật duy nhất, không so `wr_ptr`/`rd_ptr` trực tiếp). Ngưỡng này tĩnh, cố định theo tham số, chưa cộng thêm margin cho "1 group đang dở" (mục 10) — cần verify bằng testbench ở mọi tổ hợp `kernel_size`/`num_cin_tiles`, đặc biệt group ngắn hơn `PIPE_DELAY_TOTAL` (ví dụ kernel 1×1), trước khi coi ngưỡng 7 là đủ an toàn.
- **`ofifo_overflow`:** cờ debug sticky (set khi `push` xảy ra lúc `count==OFIFO_DEPTH`, không tự clear), báo hiệu `control_fsm` đã không tôn trọng `ofifo_almost_full` đúng cách; không được phép xảy ra trong vận hành bình thường.
- **`ofifo_empty`:** phản ánh `count==0`, tức FIFO đã được tiêu thụ hết qua `out_ready` — không liên quan tới việc `control_fsm` đã phát/nhận hết tap trong pipeline hay chưa. Tín hiệu này **không dùng để quyết định thoát `S_DRAIN`**: điều kiện thoát `S_DRAIN` ở mục 5.10.1 chỉ cần tap cuối **được `output_fifo` chấp nhận** (`push` đã xảy ra cho entry cuối), không cần chờ consumer bên ngoài rút hết qua `out_ready` — dùng `ofifo_empty` cho mục đích đó sẽ làm `control_fsm` phụ thuộc không cần thiết vào tốc độ tiêu thụ output, đi ngược mục đích buffer tách rời compute khỏi consume (mục 7).

### 5.10 Control FSM

#### 5.10.1 Bảng state

| State | Điều kiện vào | Hành động trong state | Điều kiện ra |
|---|---|---|---|
| `S_IDLE` | reset / sau DONE | chờ `CTRL.START=1` | START=1 & ERROR=0 → `S_CALC_DERIVED` |
| `S_CALC_DERIVED` | — | tính `num_cin_tiles, num_cout_tiles, out_h, out_w, pad_top, pad_left` | luôn → `S_LOAD_WEIGHT` |
| `S_LOAD_WEIGHT` | — | nhận `wload_*`, ghi vào weight mem theo địa chỉ tăng dần | `wload_last=1` → `S_LOAD_BIAS` |
| `S_LOAD_BIAS` | — | nhận `bload_*`, ghi vào bias mem | `bload_last=1` → `S_RUN` |
| `S_RUN` | — | mỗi cycle (nếu không bị stall — mục 5.10.3): phát `rd_en=1` tới `line_buffer` + `weight_mem` tại `(oy,ox,ky,kx,cin_tile_cnt)` hiện tại; nếu là tap đầu group (`ky=kx=cin_tile_cnt=0`) thì đồng thời phát `rd_en` tới `bias_mem` tại `rd_base = cout_tile_cnt * COUT_TILE` (tính trong `control_fsm`, xem mục 5.3); tính tổ hợp `first_in = (ky==0 && kx==0 && cin_tile_cnt==0)`, `last_in = (ky==kernel_size-1 && kx==kernel_size-1 && cin_tile_cnt==num_cin_tiles-1)`; đẩy `{first_in, last_in}` vào shift register `PIPE_DELAY_TREE` tầng; đẩy `cout_tile_cnt`/bias vào shift register khớp độ trễ cho post-proc; tăng counter theo thứ tự `cin_tile_cnt→kx→ky→cout_tile_cnt→ox→oy` mỗi cycle (mục 5.10.2) | đã phát xong tap cuối cùng của toàn layer (hết `oy`) → `S_DRAIN` |
| `S_DRAIN` | — | không phát tap mới; chờ pipeline xả hết (đếm `drain_cnt` tới `PIPE_DELAY_TOTAL=9` cycle kể từ tap cuối cùng được phát, hoặc theo dõi `post_processing.valid_out` của tap cuối) | tap cuối cùng đã qua `post_processing.valid_out` **và** được `output_fifo` chấp nhận → `S_DONE` |
| `S_DONE` | — | set `STATUS.DONE=1`, `BUSY=0` | luôn → `S_IDLE` |

#### 5.10.2 Thứ tự tăng counter trong `S_RUN` (mỗi cycle, không chờ MAC xong)

```
cin_tile_cnt++
if (cin_tile_cnt == num_cin_tiles) begin
  cin_tile_cnt = 0; kx_cnt++
  if (kx_cnt == kernel_size) begin
    kx_cnt = 0; ky_cnt++
    if (ky_cnt == kernel_size) begin
      ky_cnt = 0; cout_tile_cnt++
      if (cout_tile_cnt == num_cout_tiles) begin
        cout_tile_cnt = 0; ox_cnt++
        if (ox_cnt == out_w) begin
          ox_cnt = 0; oy_cnt++
          if (oy_cnt == out_h) → chuyển S_DRAIN (đã phát hết)
        end
      end
    end
  end
end
```

Đây là vòng lặp pseudocode mục 2.2, với mỗi bước lặp trong cùng (`cin_tile`→`kx`→`ky`) chạy mỗi cycle liên tục — kết quả MAC tương ứng tự khớp 5 cycle sau nhờ shift register ở mục 5.10.4, không cần FSM chờ.

#### 5.10.3 Điều kiện stall trong `S_RUN`

1. **`ofifo_almost_full=1`**: chỉ kiểm tra tại cycle chuẩn bị bắt đầu **group mới** (`cin_tile_cnt=0 && kx=0 && ky=0`, tức chuẩn bị phát `first_in`); nếu đầy, giữ nguyên counter, không phát `rd_en`, chờ hết đầy. Không dừng giữa chừng 1 group đang phát tap — tránh phức tạp hoá việc resume dở dang giữa 1 chuỗi tap chưa `last_in`.
2. **`line_buffer.win_ready=0`** cho dòng cần đọc: kiểm tra trước khi phát `rd_en` cho tap đầu tiên dùng dòng mới.

Vì stall chỉ xảy ra ở ranh giới group, `first_in`/`last_in` của 1 group không bao giờ bị tách rời bởi stall — chỉ cần chèn "bubble" (cycle không có tap hợp lệ, `valid_pipe=0`) vào đúng vị trí shift register khi stall xảy ra.

#### 5.10.4 Shift register trễ khớp (delay-matching), sống trong `control_fsm.v`

```systemverilog
// Tầng trễ cho accumulator_bank — độ sâu PIPE_DELAY_TREE = 5
logic valid_pipe [PIPE_DELAY_TREE-1:0];  // 0 = bubble khi stall
logic first_pipe [PIPE_DELAY_TREE-1:0];
logic last_pipe  [PIPE_DELAY_TREE-1:0];

always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        for (int i = 0; i < PIPE_DELAY_TREE; i++) valid_pipe[i] <= 1'b0;
    end else begin
        valid_pipe[0] <= tap_issued_this_cycle;   // 0 nếu đang stall
        first_pipe[0] <= first_in_comb;
        last_pipe[0]  <= last_in_comb;
        for (int i = 1; i < PIPE_DELAY_TREE; i++) begin
            valid_pipe[i] <= valid_pipe[i-1];
            first_pipe[i] <= first_pipe[i-1];
            last_pipe[i]  <= last_pipe[i-1];
        end
    end
end

assign accumulator_bank_valid_in = valid_pipe[PIPE_DELAY_TREE-1];
assign accumulator_bank_first_in = first_pipe[PIPE_DELAY_TREE-1];
assign accumulator_bank_last_in  = last_pipe[PIPE_DELAY_TREE-1];
```

Một shift register tương tự nhưng chỉ cần giữ `cout_tile_cnt`/`rd_bias` của group (không phải mỗi tap) dùng để đưa đúng `bias[]` tới `post_processing.valid_in` — độ sâu phụ thuộc thời điểm phát `rd_en` cho `bias_mem` (đầu group) so với thời điểm `accumulator_bank.valid_out` pulse (cuối group, cách nhau tối đa `kernel_size²×num_cin_tiles - 1` cycle + `PIPE_DELAY_TREE`), cần tính cụ thể theo `kernel_size`/`num_cin_tiles` runtime khi viết RTL.

#### 5.10.5 Bộ đếm cần thiết

| Tên | Width | Miền giá trị |
|---|---|---|
| `oy_cnt` | 10 bit | 0 .. out_h-1 |
| `ox_cnt` | 10 bit | 0 .. out_w-1 |
| `cout_tile_cnt` | 2 bit | 0 .. num_cout_tiles-1 |
| `ky_cnt` | 3 bit | 0 .. kernel_size-1 |
| `kx_cnt` | 3 bit | 0 .. kernel_size-1 |
| `cin_tile_cnt` | 2 bit | 0 .. num_cin_tiles-1 |
| `drain_cnt` | 4 bit | đếm 0..`PIPE_DELAY_TOTAL` trong `S_DRAIN` |

---

## 6. Port List (top-level `conv_accel_top`)

| Tên | Hướng | Width | Mô tả |
|---|---|---|---|
| `clk` | in | 1 | Clock |
| `rst_n` | in | 1 | Active-low reset |
| `cfg_addr` | in | 8 | Địa chỉ thanh ghi config |
| `cfg_wdata` | in | 32 | Dữ liệu ghi |
| `cfg_wen` | in | 1 | Write enable |
| `cfg_rdata` | out | 32 | Dữ liệu đọc |
| `cfg_ren` | in | 1 | Read enable |
| `wload_valid` | in | 1 | Weight stream valid |
| `wload_ready` | out | 1 | Weight stream ready |
| `wload_data` | in | 512 | 1 tile trọng số CIN_TILE×COUT_TILE |
| `wload_last` | in | 1 | Đánh dấu word cuối |
| `bload_valid` | in | 1 | Bias stream valid |
| `bload_ready` | out | 1 | Bias stream ready |
| `bload_data` | in | 32 | 1 giá trị bias |
| `bload_last` | in | 1 | Đánh dấu word cuối |
| `in_valid` | in | 1 | Input pixel valid |
| `in_ready` | out | 1 | Input pixel ready |
| `in_data` | in | 256 | Toàn bộ channel của 1 pixel |
| `out_valid` | out | 1 | Output valid |
| `out_ready` | in | 1 | Output ready (backpressure) |
| `out_data` | out | 64 | COUT_TILE giá trị INT8 |
| `out_valid_mask` | out | 8 | Lane nào hợp lệ (group cuối) |
| `busy` | out | 1 | Đang tính toán |
| `done` | out | 1 | Hoàn thành 1 layer |
| `error` | out | 1 | Config lỗi |

**Quy tắc handshake valid/ready:** chuẩn AXI-Stream — bên gửi giữ `valid` và dữ liệu ổn định cho đến khi thấy `ready=1` tại cạnh clock; không được rút `valid` khi chưa được `ready` chấp nhận.

---

## 7. Xử lý edge case (tóm tắt tham chiếu)

| Edge case | Cách xử lý |
|---|---|
| Padding biên ảnh | Line buffer trả activation = 0 khi `is_pad=1` (mục 5.4), không cần lưu dữ liệu ảo |
| Cin/Cout không chia hết tile | Phần mềm zero-pad weight/bias tensor; output dùng `out_valid_mask` đánh dấu lane hợp lệ ở group cuối |
| Overflow accumulator | ACC_WIDTH=32 đủ margin cho phạm vi scope (mục 4); post-proc bắt buộc saturate về INT8 sau requant |
| Backpressure output | Vì datapath tính toán không có đường `ready` ngược (chỉ chạy theo `valid_in`), `output_fifo.v` phải có buffer nội bộ depth `OFIFO_DEPTH=16` để hấp thụ dữ liệu đang "bay" trong pipeline (tối đa `PIPE_DELAY_TOTAL=9` kết quả); `control_fsm` dừng phát tap mới ở ranh giới group khi `ofifo_almost_full=1` (mục 5.10.3), trước khi FIFO thật sự đầy |
| Input chưa sẵn sàng | `in_ready` gate bởi `line_buffer.win_ready`; `rd_en` cho tap đầu group mới chỉ phát khi dòng cần đọc đã nạp đủ |

---

## 8. Worked Example — Cycle-level Walkthrough

**Cấu hình ví dụ:** `kernel_size=3, stride=1, pad_mode=VALID, in_channels=8 (=CIN_TILE → num_cin_tiles=1), out_channels=8 (=COUT_TILE → num_cout_tiles=1), in_height=5, in_width=5` → `out_h=out_w=3`.

Mỗi pixel = đúng 1 group = 9 tap (`3×3×1`). Vì datapath streaming liên tục, FSM phát tap kế tiếp mỗi cycle — không chờ MAC của tap trước xong:

| Cycle | `S_RUN` phát tap | Tap tới `accumulator_bank.valid_in` (trễ 5 cycle) | Tap tới `post_processing.valid_out` (trễ thêm 4 cycle) |
|---|---|---|---|
| 1 | `(ky=0,kx=0,cin=0)` — `first_in=1` | — | — |
| 2 | `(0,1,0)` | — | — |
| 3 | `(0,2,0)` | — | — |
| 4 | `(1,0,0)` | — | — |
| 5 | `(1,1,0)` | — | — |
| 6 | `(1,2,0)` | `(0,0,0)` — `first_in=1`, reset acc | — |
| 7 | `(2,0,0)` | `(0,1,0)` — acc += | — |
| 8 | `(2,1,0)` | `(0,2,0)` | — |
| 9 | `(2,2,0)` — tap cuối pixel 1, `last_in=1` | `(1,0,0)` | — |
| 10 | pixel `(0,1)` bắt đầu: `(0,0,0)` — `first_in=1` | `(1,1,0)` | — |
| 11 | `(0,1,0)` (pixel 2) | `(1,2,0)` | — |
| 12 | `(0,2,0)` (pixel 2) | `(2,0,0)` | — |
| 13 | `(1,0,0)` (pixel 2) | `(2,1,0)` | — |
| 14 | `(1,1,0)` (pixel 2) | `(2,2,0)` — `last_in=1` → `accumulator_bank.valid_out=1` tại cycle 15 | `post_processing.valid_in=1` tại cycle 15 |
| 15 | `(1,2,0)` (pixel 2) | — | tầng ADD_BIAS |
| 16 | `(2,0,0)` (pixel 2) | — | tầng RELU |
| 17 | `(2,1,0)` (pixel 2) | — | tầng REQUANT_SAT |
| 18 | `(2,2,0)` (pixel 2) — `last_in=1` | — | `quant_out`/`valid_out=1` cho pixel (0,0) → đẩy vào `output_fifo` |

Kết quả pixel đầu ra ở cycle 18 (9 cycle phát tap + `PIPE_DELAY_TOTAL=9`). Vì pipeline liên tục, pixel thứ 2 chỉ cách pixel 1 đúng 9 cycle (bằng số tap/group) — thông lượng ổn định ở **1 tap/cycle, 1 pixel/9 cycle** cho cấu hình này. Tổng thời gian cho 9 pixel ≈ `9 tap × 9 pixel + 9 cycle drain cuối` ≈ **90 cycle**.

---

## 9. Danh sách file RTL

| File | Module | Mục spec |
|---|---|---|
| `conv_accel_top.v` | ghép nối toàn bộ | — |
| `cfg_reg_block.v` | Config Register Block (`cfg_reg_block.sv`) | mục 5.1 |
| `weight_mem.v` | Weight Memory & Loader (`weight_mem.sv`) | mục 5.2 |
| `bias_mem.v` | Bias Memory (`bias_mem.sv`), giao diện đọc nhận `rd_base` | mục 5.3 |
| `line_buffer.v` | Line Buffer (`line_buffer.sv`, module `line_row_buf`) | mục 5.4 |
| `pe.v` | Processing Element (`pe.sv`) | mục 5.5 |
| `pe_array.v` | PE Array (`pe_array.sv`) | mục 5.5 |
| `adder_tree.v` | Adder Tree (`adder_tree.sv`), ràng buộc `CIN_TILE=8` | mục 5.6 |
| `accumulator_bank.v` | Accumulator Bank (`accumulator_bank.sv`) | mục 5.7 |
| `post_proc.v` | Post-Processing Unit (`post_processing.sv`) | mục 5.8 |
| `output_fifo.v` | Output FIFO/Writer (`output_fifo.sv`) | mục 5.9 |
| `control_fsm.v` | Control FSM, ghép toàn bộ datapath | mục 5.10 |

---

## 10. Giả định & mục còn mở (Assumptions & Open Items)

- Giả định `weight_mem`/`line_buffer` là SRAM/BRAM 1-cycle read latency (đồng bộ), đã xác nhận qua RTL thực tế. `bias_mem` (register array nhỏ, mục 5.3) không cần infer BRAM.
- Công thức `ALMOST_FULL_THRESH = OFIFO_DEPTH - PIPE_DELAY_TOTAL = 7` (mục 5.9) là ngưỡng tĩnh, chưa cộng thêm margin cho "1 group đang dở". `OFIFO_DEPTH=16` vẫn là giá trị đề xuất ban đầu; cần testbench xác nhận ngưỡng 7 đủ an toàn cho mọi tổ hợp `kernel_size`/`num_cin_tiles`, đặc biệt các cấu hình group ngắn (1×1 kernel), trước khi coi mục này là đã đóng.
- Shift register trễ bias ở mục 5.10.4 có độ sâu phụ thuộc `kernel_size`/`num_cin_tiles` runtime — cần tính toán/kiểm chứng cụ thể bằng testbench khi ghép `control_fsm` với `bias_mem` thật.
- `adder_tree.v` hiện viết cố định cho `CIN_TILE=8` dù có parameter khai báo — nếu dự án không đổi `CIN_TILE` thì không ảnh hưởng, nhưng cần sửa thành `generate` thực sự parametric trước khi coi là module dùng lại được cho tham số khác.
- Chưa tối ưu double-buffering weight (nạp weight layer kế trong lúc layer hiện tại đang compute) — ghi nhận là future work.
- Tài liệu **Verification Plan** (golden model, testbench, coverage) cần dùng port list, bảng FSM và bảng cycle ở mục 8 làm cơ sở xây driver/monitor/scoreboard — đặc biệt cần test case kiểm tra `first_in`/`last_in` tới đúng cycle so với `tree_in`, và stress-test output FIFO gần đầy để xác nhận `control_fsm` stall đúng chỗ, không làm rớt dữ liệu.
