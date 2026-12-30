# cannedberry 发布手册

`main` 由 PR 更新。每 3 分钟从公开 GitHub API 读取分支头；仅当本仓库 `ci.yml` 最新的 `push/main` 运行与头部 SHA 相符且完成并成功，才下载该 SHA 的源码包。在独立 `ippbuild` systemd 服务中执行 `npm ci` 和构建，再次核对 SHA 与 CI，执行原有在线备份，然后原子切换链接、重启 Node。切换有短暂中断。PR、其他分支、排队中或失败的 CI 均不能发布。无需 GitHub 令牌或 SSH 入站授权。

## 安装或更新

仅适用于现有 Debian 主机：系统 Node 24、npm、Python 3、curl、tar、systemd、`iplusplus-club.service` 和 `iplusplus-club-backup.service`。保留 `/etc/iplusplus-club.env`、`/opt/iplusplus-club/data/club.sqlite`、原始代码和 Nginx。应用必须使用现有绝对数据库路径；首次发布前 `current` 指向原始目录。管理员从已审核的可信副本安装；线上仓库变更不会自动更新特权脚本或 unit。

```sh
python3 -B deploy/test_release.py
sudo bash deploy/install.sh
sudo systemctl start iplusplus-deploy.service
sudo systemctl enable --now iplusplus-deploy.timer
```

## 核验与恢复

```sh
systemctl list-timers iplusplus-deploy.timer
sudo journalctl -u iplusplus-deploy.service -n 40 --no-pager
readlink /opt/iplusplus-releases/current
curl -fsS https://iplusplus.club/api/health
```

确认 `current` 是对应的完整 SHA，服务工作目录与其一致，并核验首页引用的 JS。保留最近 3 个构建和前一版。构建、备份或 API 失败不会切换；启动或本机 `/api/health`、首页检查失败会自动退回上一版，`blocked` 记录失败 SHA，防止反复重启。修复后提交新版本。若进程在切换中被中断，下次运行根据 `pending` 恢复；检查日志确认恢复结果。手动回退：

```sh
sudo systemctl stop iplusplus-deploy.timer
# 等当前发布完成，核对 previous 和数据库兼容性
readlink /opt/iplusplus-releases/previous
sudo /usr/local/sbin/iplusplus-deploy rollback
# 合并修复后再恢复自动发布
sudo systemctl start iplusplus-deploy.timer
```

回退只切换代码，不覆盖用户数据。数据库变更必须向后兼容；破坏性迁移应暂停自动发布，安排单独维护与恢复演练。备份由现有服务保存在 `/opt/iplusplus-backups/auto/`。默认每小时空闲 20 次 API 请求；遇限流等下次重试。生产管理员应重点审核 workflow、依赖、构建脚本和数据库变更。
