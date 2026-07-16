# AGENTS.md

第二代身份证信息识别（idcardocr）。给定一张身份证照片，识别出姓名、性别、民族、出生日期、住址、身份证号码，可通过 HTTP 服务或直接函数调用使用，并提供 Docker 部署。

## 技术栈

- Python 3.6（Docker 基于 Ubuntu 18.10）
- OpenCV `opencv-contrib-python==3.4.2.16`（**必须是 contrib 版且为 3.x**，见下方“注意事项”）
- Tesseract 4.0（`tesseract-ocr` + `tesseract-ocr-chi-sim` 中文简体语言包）+ `pytesseract`
- numpy / Pillow / matplotlib
- 依赖固定在 [requirements.txt](requirements.txt)，请勿随意升级版本

## 代码结构

识别是一个三段式流水线：**定位身份证 → 定位各字段区域 → OCR 识别文本**。

- [idcard_recognize.py](idcard_recognize.py) — 入口。
  - `process(img_name)`：串联 `findidcard.find()` 和 `idcardocr.idcardocr()`，返回结果字典（含 `error` 字段：0 成功 / 1 失败）。
  - `http_server()`：`ForkingMixIn` 的 HTTP 服务，默认监听 8080，`POST` multipart 表单字段名为 `pic`，上传图片先落盘到 `tmp/`。`__main__` 直接启动服务。
- [findidcard.py](findidcard.py) — `findidcard.find()`：用 SIFT 特征点 + FLANN 匹配 + 单应性变换（Homography），把倾斜/透视的身份证从原图中裁正、透视矫正为标准视图（模板为 `idcard_mask.jpg`）。
- [idcardocr.py](idcardocr.py) — 核心识别逻辑：
  - `idcardocr(imgname, mode=1)`：`mode=1` 识别全部字段，`mode=0` 只识别姓名+身份证号+出生日期。
  - `find_*()`（name/sex/nation/address/idnum）：用 `cv2.matchTemplate` 模板匹配定位字段标签，按相对偏移裁出字段区域。
  - `get_*()`：对裁出区域做灰度化 → 直方图拉伸（`hist_equal`）→ 自适应阈值 → 轮廓过滤 → 调 `pytesseract` 识别。
  - 出生日期不单独 OCR，而是从身份证号第 7–14 位切片得到（`get_idnum_and_birth`）。

## 掩码/模板图片（重要）

仓库根目录有一批 `*_mask.jpg` 和 `*_mask_1280.jpg` / `*_mask_1920.jpg`，是模板匹配用的字段标签模板。

- 全局缩放系数 `x = 1280.0/3840.0`，`pixel_x = 1280`（在 [idcardocr.py:11](idcardocr.py#L11)）。所有 `find_*` 读取的是 `*_mask_1280.jpg`（即 `*_mask_%s.jpg % pixel_x`）。
- `_1280` / `_1920` 后缀的图由 `generate_mask()` 从原始 `*_mask.jpg` 按 `x` 缩放生成；改变 `x`/`pixel_x` 后需重新生成对应尺寸的模板。
- 这些图片是运行时必需的资源，**不要删除或移动**；程序依赖当前工作目录能读到它们（用相对路径，见下）。

## 运行与调试

本机安装依赖：

```bash
sudo apt install python3 python3-pip tesseract-ocr tesseract-ocr-chi-sim tzdata libsm6 libxext6 python3-tk -y
sudo pip3 install -r requirements.txt
```

启动 HTTP 服务（默认 8080）：

```bash
python3 idcard_recognize.py
```

命令行/交互式识别本地图片：

```python
import idcard_recognize
print(idcard_recognize.process('testimages/3.jpg'))
```

发图测试：

```bash
curl --request POST --url http://127.0.0.1:8080 \
  --header 'content-type: multipart/form-data; boundary=----WebKitFormBoundary7MA4YWxkTrZu0gW' \
  --form 'pic=@./testimages/3.jpg'
```

Docker：

```bash
docker build -t idcardocr .
docker run -d -p 8080:8080 idcardocr
```

测试样例图放在 [testimages/](testimages/)；`tmp/` 是 HTTP 上传的落盘目录。

## 注意事项与约定

- **相对路径依赖工作目录**：`find*`、模板、`tmp/` 均用相对路径。运行时务必在仓库根目录（Docker 里 `WORKDIR /idcardocr`），否则读不到模板或写不进 `tmp/`。
- **OpenCV 版本敏感**：代码用了 `cv2.xfeatures2d.SIFT_create()`（专利算法，在 contrib 中）和 `cv2.findContours` 返回三个值的 3.x API（`image, contours, hierarchy = cv2.findContours(...)`）。升级到 OpenCV 4.x 会破坏 SIFT 可用性和 findContours 返回签名，务必保持 `opencv-contrib-python==3.4.2.16`。
- **UMat 与 OpenCL**：大量使用 `cv2.UMat`（OpenCL 加速）。默认在 `http_server()` 里 `cv2.ocl.setUseOpenCL(False)` 关闭；开启并不加快单张速度，但能提升并发吞吐。改动图像处理代码时注意 `UMat` 与 `Mat` 的相互转换（`cv2.UMat.get()` / `cv2.UMat()`）。
- **无自动化测试**：[Jenkinsfile](Jenkinsfile) 只跑 `python --version`，没有单元测试。验证改动请用 `testimages/` 里的图跑 `process()` 观察输出，不要假设有测试覆盖。
- **代码风格**：现有代码有大量被注释掉的调试代码（`showimg`、`cv2.imwrite`、旧的 `-psm` 写法等），是刻意保留的调试开关，改动时保持一致风格，不要顺手清理。
- 注释以中文为主，跟随现有语言习惯。
