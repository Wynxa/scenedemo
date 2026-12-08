# construction405.ggff.net：Cloudflare Tunnel 上线步骤

目标访问地址：`https://construction405.ggff.net`。

## 控制台托管 Tunnel（推荐）

1. 确认 `ggff.net` 已加入当前 Cloudflare 账户，状态为 **Active**。
2. 在 Cloudflare **Zero Trust → Networks → Tunnels** 创建 Tunnel，名称填写 `scenedemo-gpu-server`。
3. 在 GPU 服务器安装 `cloudflared`，使用管理员 PowerShell 执行 Cloudflare 页面生成的命令：

```powershell
cloudflared.exe service install <TUNNEL_TOKEN>
Get-Service cloudflared
```

4. 在该 Tunnel 的 **Public Hostname** 中新增：

| 字段 | 值 |
|---|---|
| Subdomain | `construction405` |
| Domain | `ggff.net` |
| Type | `HTTP` |
| URL | `127.0.0.1:80` |

5. 服务器本地先启动 MySQL、Redis、Flask 后端和 Nginx。确认以下地址都可访问：

```text
http://127.0.0.1/
http://127.0.0.1/api/health
```

6. 浏览器打开 `https://construction405.ggff.net`，应进入系统登录页；再打开 `https://construction405.ggff.net/api/health`，应返回 `{"status":"ok"}`。

## 本地 YAML 管理 Tunnel（备选）

```powershell
cloudflared tunnel login
cloudflared tunnel create scenedemo-gpu-server
Copy-Item deploy/cloudflare/construction405.ggff.net.config.yml.example deploy/cloudflare/config.yml
cloudflared tunnel route dns scenedemo-gpu-server construction405.ggff.net
cloudflared tunnel --config E:/Deploy/scenedemo/deploy/cloudflare/config.yml run
```

编辑 `config.yml` 时仅替换 Tunnel UUID 与 Windows 用户名；主机名已固定为 `construction405.ggff.net`。

## 上线安全要求

- 不开放服务器的 `5000`、`3306`、`6379` 公网端口。
- 修改默认 `admin/admin123` 账户密码。
- 为 `construction405.ggff.net` 配置 Cloudflare Access，限制可访问的邮箱或一次性验证码用户。
- Tunnel token、凭据 JSON、数据库密码和 JWT 密钥均不得提交 Git。
