"""Trusted administrator terminal only; no passwords in arguments, logs or AI."""
import argparse
import getpass
import sys
import warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description='管理员交互绑定本人邮箱，无需 HTTPS 页面。')
    parser.add_argument('--userid', required=True, help='已登记的业务企微 UserID，例如 nep')
    parser.add_argument('--history-days', type=int, choices=(0, 30, 90, 365), default=None,
                        help='兼容旧参数；本命令不再导入历史，历史由管理员单独触发')
    args = parser.parse_args(argv)
    if not sys.stdin.isatty():
        print('请使用交互终端运行；不要通过管道、聊天或命令参数传入授权码。')
        return 1

    from app.mail import setup
    from app.mail.accounts import account_configs
    try:
        setup.authorized(args.userid)
        address = account_configs()[args.userid]['address']
        print(f'准备绑定用户：{args.userid}；邮箱：{address}')
        print('只保存邮箱绑定，不导入历史、不发送邮件；历史导入请使用管理员独立命令。')
        print('若已有绑定，验证成功后将替换原授权码；原同步断点保留。')
        if input('确认账号无误请输入 YES，其他输入取消：').strip() != 'YES':
            print('已取消，未修改配置。')
            return 0
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('请输入客户端专用密码/授权码（不显示）：')
        result = setup.save_credentials(args.userid, password)
        print(result['message'])
        print('没有登记历史导入任务。需启用正式实时服务以记录连接后的新增邮件。')
        return 1 if result.get('sync_status') == 'failed' else 0
    except (KeyboardInterrupt, EOFError):
        print('\n操作中断；请通过邮箱状态核实是否已经保存。')
        return 1
    except getpass.GetPassWarning:
        print('终端不能隐藏输入，已停止；请使用正常交互终端。')
        return 1
    except ValueError as exc:
        print(str(exc))  # Shared setup validation messages never contain credentials.
        return 1
    except Exception:
        print('绑定未正常完成，请检查账号权限、存储和邮箱连接；不要将授权码写入日志。')
        return 1



if __name__ == '__main__':
    raise SystemExit(main())
