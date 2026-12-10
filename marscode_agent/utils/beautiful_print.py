from rich.console import Console
from rich.panel import Panel
from rich.box import HEAVY

def border_print(*message):
    console = Console()
    message = [str(factor) for factor in message]
    panel = Panel(" ".join(message), expand=True, title="ByteDance MarsCode Agent", box=HEAVY)
    console.print(panel)

# 测试
# message = "This is a test message.\nIt has multiple lines."
# print_with_rich_border(message)