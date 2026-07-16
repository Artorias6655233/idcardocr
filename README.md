# 第二代身份证信息识别
可识别身份证上所有信息：姓名，性别，民族，出生日期，住址，身份证号码。提供Docker镜像部署方式
* 2018/8/21 更新，应该较大提升了准确率
* 2018/11/8 更新，优化算法，更新至tesseract4.0, 单张图片识别时间降低到*3s*以下
# 依赖：
> 本项目在Ubuntu 18.10基于tesseract 4.0 rc3，OpenCV2; 使用Python3.6进行开发<br>
> apt依赖安装：<br>
>`sudo apt install python3 python3-pip tesseract-ocr tesseract-ocr-chi-sim tzdata libsm6 libxext6 python3-tk -y` <br><br>
> Python依赖安装：<br>
>`sudo pip3 install -r idcardocr/requirements.txt`<br><br>
> ~~tessdata配置：~~<br>
> ~~`sudo cp tessdata/* /usr/share/tesseract-ocr/tessdata`~~<br>
# 使用方法：
> 识别本地图片<br>
> `import idcard_recognize;print idcard_recognize.process('testimages/3.jpg')`<br><br>
> http_server远程接收图片<br>
> `python3 idcard_recognize.py`  <br>
> 默认监听端口为8080 <br><br>
> Docker运行http_server:  <br>
> `docker pull raymondwong/idcardocr;docker run -d -p 8080:8080 raymondwong/idcardocr`  <br>
>> 测试:  <br>
>>> 使用curl向服务器发送图片:  <br>
>>>`curl --request POST \
  --url http://127.0.0.1:8080 \
  --header 'content-type: multipart/form-data; boundary=----WebKitFormBoundary7MA4YWxkTrZu0gW' \
  --form 'pic=@./testimages/3.jpg'`  <br><br>
>>> 使用Postman：  <br>
>>> ![avatar](postman.jpg) <br>

# 性能<br>
> 平台： I5 8259u + 16g macOS 13.14 关闭OpenCL<br>
处理单张图片时间在2.5秒左右（单张图片只能使用单核心）  <br>
~~处理4张图片时间也是4秒左右（4核心）~~  <br>
关于OPENCL: 开启并不会使单张图片处理速度加快，但是能让你在同时间处理更多图片（譬如I5 6500每秒能处理4张图片，开启OPENCL后每秒能处理6张图片） <br> 
开启OPENCL： 默认关闭，可以自行修改`idcard_recognize.http_server`中的`cv2.ocl.setUseOpenCL(False)`开启

# ROS2 摄像头接入（./node）
> `./node` 目录下新增了三个 ROS2 脚本，把摄像头实时画面接入本仓库的身份证识别流程，并把结果落盘保存：
> - `listen_topic.py`：通用 ROS2 topic 监听脚本，不绑定消息类型，可以用来查看任意 topic 的数据，排查摄像头 topic 是否正常发布。
> - `camera_idcard_recognizer.py`：订阅摄像头的压缩图像 topic（默认 `/camera/camera/color/image_rect_raw/compressed`，`sensor_msgs/msg/CompressedImage`），把每一帧转发给 `idcard_recognize.py` 的 HTTP 接口做识别；识别结果打印到终端，同时发布到 `/idcard/recognition_result`（`std_msgs/msg/String`，内容是 JSON）供下游订阅。识别较慢（2~3秒/次），所以脚本会节流：同一时间只有一次识别在进行，识别期间收到的新帧直接丢弃。
> - `save_idcard_result.py`：订阅上面的识别结果 topic，把识别成功（`error == 0`）的结果追加保存为可读文本，写入 `./results/idcard_results.txt`（加 `--include-errors` 可以连识别失败的也记录）。

> 为什么是"ROS 节点转发 + HTTP 识别"而不是在 ROS 节点里直接 `import idcardocr`：本仓库的识别流程依赖 `opencv-contrib-python==3.4.2.16`（用到 `xfeatures2d.SIFT` 和旧版 3 返回值的 `cv2.findContours`）和 `pytesseract`/`tesseract-ocr`；而 ROS2（如 humble）的 `rclpy` 只有针对系统 python3.10 编译好的二进制，这个解释器下装的通常是新版 opencv（没有 xfeatures2d，`findContours` 只返回 2 个值），两套依赖没法装进同一个 python 环境。所以让 ROS 节点只负责"订阅摄像头 + 转发图像"，识别流程仍跑在原来装好正确依赖的环境里（比如本仓库自带的 Docker 镜像），两边通过 `idcard_recognize.py` 已有的 HTTP 接口解耦。

## 全流程使用方法
> 1. 启动识别服务（在装有 `opencv-contrib-python==3.4.2.16` + tesseract 的环境/容器里）：<br>
> `docker build -t idcardocr .`<br>
> `docker run -d -p 8080:8080 idcardocr`<br>
> 或者本地已装好依赖的环境：`python3 idcard_recognize.py`<br><br>
> 2. 在 ROS2 环境下（以 humble 为例）启动摄像头识别节点，**必须用系统 python3.10，不能用 conda/anaconda 的 python**（rclpy 的编译产物只匹配系统 python3.10）：<br>
> `source /opt/ros/humble/setup.bash`<br>
> `/usr/bin/python3.10 node/camera_idcard_recognizer.py`<br><br>
> 3. 启动结果保存节点，把识别结果落盘到 `./results/idcard_results.txt`：<br>
> `/usr/bin/python3.10 node/save_idcard_result.py`<br><br>
> 4. 如果怀疑摄像头 topic 没有数据，可以先用通用监听脚本排查：<br>
> `/usr/bin/python3.10 node/listen_topic.py /camera/camera/color/image_rect_raw/compressed`
