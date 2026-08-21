from pathlib import Path
import sys


def review_file(file_path: Path) -> list[str]:
    """检查一个 Python 文件，返回发现的问题。"""
    issues = []

    content = file_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    for line_number, line in enumerate(lines, start=1):
        if "eval(" in line:
            issues.append(
                f"{file_path}:{line_number} [高风险] "
                "发现 eval()，可能执行不可信代码"
            )

        if "except:" in line:
            issues.append(
                f"{file_path}:{line_number} [中风险] "
                "不要使用空 except，它会隐藏真正的错误"
            )

        if "password =" in line.lower():
            issues.append(
                f"{file_path}:{line_number} [高风险] "
                "代码中可能包含硬编码密码"
            )

    return issues


def main() -> None:
    if len(sys.argv) != 2:
        print("使用方法：python review_agent.py <文件路径>")
        return

    target_file = Path(sys.argv[1])

    if not target_file.exists():
        print(f"文件不存在：{target_file}")
        return

    issues = review_file(target_file)

    if not issues:
        print("审查完成，没有发现明显问题。")
        return

    print(f"审查完成，发现 {len(issues)} 个问题：")

    for issue in issues:
        print(f"- {issue}")


if __name__ == "__main__":
    main()