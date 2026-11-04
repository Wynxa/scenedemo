# SceneDemo：通过 Cloudflare Tunnel 使用公网域名访问

本方案将访问链路固定为：

```text
浏览器
  → https://demo.你的域名
  → Cloudflare 边缘网络（TLS 证书、DNS、可选 Access）
  → Cloudflare Tunnel 的出站加密连接
  → 本机 Nginx（127.0.0.1:80）
  → Flask 后端（127.0.0.1:5000）和前端静态文件
```

Cloudflare Tunnel 是由服务器主动向 Cloudflare 建立的出站连接。因此不需要公网 IP、路由器端口映射、DDNS，也不需要向公网开放 80、443 或 5000 端口。

## 1. 上线前必须满足的条件

1. 域名已添加到同一个 Cloudflare 账户并处于 Active 状态；通常意味着域名 DNS 已委托给 Cloudflare。
2. 新机器上已完成 [GPU新机器部署指南.md](GPU新机器部署指南.md) 的后端、MySQL、Redis、前端构建与 Nginx 部署。
3. 在服务器本机访问 `http://127.0.0.1/` 能打开系统；访问 `http://127.0.0.1/api/health` 能返回 `{"status":"ok"}`。
4. 公网演示前已修改默认管理员密码，并建议启用 Cloudflare Access 限制访问人员。

## 2. 推荐方案：Cloudflare 控制台托管 Tunnel

这是 Windows 服务器最省心的方式。Tunnel 的凭据由 Cloudflare 服务令牌管理，不需要把 JSON 凭据复制到项目目录。

### 2.1 在 Cloudflare Zero Trust 创建 Tunnel

1. 登录 Cloudflare Dashboard，进入 **Zero Trust**。
2. 进入 **Networks → Tunnels**，选择 **Create a tunnel**。
3. Tunnel 名称建议填写 `scenedemo-gpu-server`。
4. 选择 **Windows** 连接器，复制控制台给出的安装命令和 Tunnel token。

### 2.2 在 GPU 服务器安装并作为服务运行

1. 从 Cloudflare 官方下载页安装 `cloudflared` Windows 客户端。
2. 使用管理员 PowerShell 执行控制台给出的命令。其形式通常为：

```powershell
cloudflared.exe service install <TUNNEL_TOKEN>
```

3. 确认服务状态：

```powershell
Get-Service cloudflared
```

服务状态应为 `Running`。Cloudflared 会随 Windows 启动自动连接 Cloudflare。

### 2.3 绑定公网域名

在该 Tunnel 的 **Public Hostname** 中新增一条规则：

| 字段 | 填写内容 |
|---|---|
| Subdomain | `demo`，也可换成你希望使用的二级域名 |
| Domain | 选择你已有且已托管到 Cloudflare 的域名 |
| Type | `HTTP` |
| URL | `127.0.0.1:80` |

保存后，Cloudflare 会自动创建对应的 DNS 记录。此时访问 `https://demo.你的域名` 即会经过 Tunnel 转到 Nginx。

> 若希望使用根域名，例如 `https://你的域名`，将 Subdomain 留空即可；但更推荐将 Demo 放在 `demo.你的域名`，避免影响主站。

## 3. 备选方案：本地配置文件管理 Tunnel

当你希望所有转发规则都由服务器上的 YAML 文件管理时，使用本方案。

### 3.1 登录并创建 Tunnel

```powershell
cloudflared tunnel login
cloudflared tunnel create scenedemo-gpu-server
```

第二条命令会输出 Tunnel UUID，并在用户目录 `.cloudflared` 下创建凭据 JSON 文件。

### 3.2 配置域名与服务地址

复制 [config.yml.example](../deploy/cloudflare/config.yml.example) 为 `deploy/cloudflare/config.yml`，并替换：

- `<TUNNEL_UUID>`：创建 Tunnel 时得到的 UUID。
- `<WINDOWS_USER>`：运行 Cloudflared 的 Windows 用户名。
- `demo.example.com`：你的真实公网域名，例如 `demo.example.cn`。

为该 Tunnel 创建 DNS 记录：

```powershell
cloudflared tunnel route dns scenedemo-gpu-server demo.你的域名
```

### 3.3 测试运行

```powershell
cloudflared tunnel --config E:/Deploy/scenedemo/deploy/cloudflare/config.yml run
```

确认公网域名可访问后，再将该命令注册为 Windows 计划任务或服务，以保证服务器重启后 Tunnel 自动恢复。

## 4. Nginx 配置要求

本项目已提供 [nginx.windows.conf.example](../deploy/nginx/nginx.windows.conf.example)。Cloudflare Tunnel 的目标地址为 `http://127.0.0.1:80`，因此 Nginx 需要保持以下代理关系：

| 请求路径 | Nginx 处理方式 |
|---|---|
| `/` | 返回 `frontend/dist` 的 Vue 单页应用，并支持路由回退。 |
| `/api/` | 转发至 Flask `127.0.0.1:5000`。 |
| `/socket.io/`、`/ws/` | 升级并转发 WebSocket/Sokcet.IO 连接。 |
| `/uploads/` | 转发至 Flask 的上传文件路由。 |

Cloudflare 已在公网边缘处理 HTTPS 证书；服务器本机 Nginx 使用 HTTP 80 即可。若后续需要端到端加密，可把 Nginx 配置为 HTTPS，并在 Cloudflare SSL/TLS 中使用 Full (strict) 模式。

## 5. 安全上线清单

- 不要开放 Windows 防火墙的 `5000`、`3306`、`6379` 给公网。
- Nginx 只监听本机或内网需要的端口；公网入口由 Cloudflare Tunnel 提供。
- 修改系统初始化的默认账户密码，尤其是 `admin/admin123`。
- 设置长且互不相同的 `SECRET_KEY` 与 `JWT_SECRET_KEY`。
- 在 Cloudflare Zero Trust 中为 `demo.你的域名` 配置 **Access Application**，仅允许指定邮箱、组织域名或一次性验证码用户访问。
- 定期备份 MySQL 数据库、`backend/uploads/` 和未纳入 Git 的模型/运行时配置。
- Cloudflare Tunnel token 和本地凭据 JSON 等同于服务访问密钥，只能保存在服务器受保护位置，不能提交 Git 或发送到公开聊天。

## 6. 验收步骤

```text
1. 本机：127.0.0.1:5000/api/health 返回 status=ok
2. 本机：127.0.0.1/ 显示登录页
3. Cloudflare Dashboard：Tunnel 状态为 Healthy
4. 公网：https://demo.你的域名/ 显示登录页
5. 公网：https://demo.你的域名/api/health 返回 status=ok
6. 公网：上传图像并运行一条完整推理任务，确认 API、上传和长连接均可用
```

## 7. 常见问题

| 现象 | 优先检查项 |
|---|---|
| Tunnel 显示 Inactive | Windows `cloudflared` 服务是否运行、服务器能否访问互联网、token 是否正确。 |
| 域名报 1016 或找不到主机 | 域名是否处于 Cloudflare Active 状态、Public Hostname 是否已保存、DNS 记录是否已创建。 |
| 公网访问 502/503 | 本机 Nginx 是否运行、`127.0.0.1:80` 是否可打开、Tunnel 服务 URL 是否设置为 `http://127.0.0.1:80`。 |
| 前端可打开但接口失败 | 检查 Nginx `/api/` 代理、Flask 是否在 5000 端口运行、`/api/health` 是否可用。 |
| 上传或推理超时 | 检查 Nginx 的 100 MB 上传限制、900 秒代理超时、GPU 是否可用及推理日志。 |
