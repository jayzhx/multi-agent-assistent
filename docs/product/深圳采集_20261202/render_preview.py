"""从交付工作簿提取前几行，按模版列宽生成核对用网格预览。"""
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8")
base = Path(__file__).resolve().parent
ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 13)
header_font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 13)
title_font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 19)

def wrap(text, selected_font, width):
    result, line = [], ""
    for char in str(text):
        if char == "\n" or selected_font.getlength(line + char) > width:
            result.append(line)
            line = "" if char == "\n" else char
        else:
            line += char
    return result + [line]

with zipfile.ZipFile(base / "深圳_产品导入资料_全区域_20261202.xlsx") as package:
    for index, name in [(1, "flight_products"), (2, "hotel_products"), (3, "car_products"), (4, "待补充资料"), (5, "导入说明")]:
        sheet = ET.fromstring(package.read(f"xl/worksheets/sheet{index}.xml"))
        widths = [round(float(col.get("width")) * 7 + 5) for col in sheet.find("m:cols", ns)]
        saved_rows = list(sheet.find("m:sheetData", ns))[:4]
        image = Image.new("RGB", (sum(widths) + 32, 55 + sum(round(float(row.get('ht', '15')) * 4 / 3) for row in saved_rows) + 35), "white")
        draw = ImageDraw.Draw(image)
        draw.text((16, 12), f"{name}  ·  从已保存工作簿读取的网格核对预览", font=title_font, fill="#244462")
        y = 55
        for row_index, row in enumerate(saved_rows):
            height = round(float(row.get("ht", "15")) * 4 / 3)
            cells = {''.join(c.get('r').rstrip('0123456789')): c for c in row}
            x = 16
            for column_index, width in enumerate(widths):
                cell = cells.get(chr(65 + column_index))
                text = ""
                if cell is not None:
                    text = ''.join(cell.itertext())
                    if cell.get("t") == "b":
                        text = "TRUE" if text == "1" else "FALSE"
                    if cell.get("t") == "n" and column_index == 3:
                        text = f"{float(text):.2f}"
                background = "#244462" if row_index == 0 else "#FFFFFF"
                foreground = "#FFFFFF" if row_index == 0 else "#203040"
                draw.rectangle((x, y, x + width, y + height), fill=background, outline="#D9E2EC")
                selected_font = header_font if row_index == 0 else font
                lines = wrap(text, selected_font, width - 12)
                limit = max(1, (height - 10) // 19)
                for line_index, line in enumerate(lines[:limit]):
                    right_aligned = row_index > 0 and cell is not None and cell.get('t') == 'n'
                    text_x = x + width - 6 - selected_font.getlength(line) if right_aligned else x + 6
                    draw.text((text_x, y + 5 + line_index * 19), line, font=selected_font, fill=foreground)
                x += width
            y += height
        path = base / f"preview_{name}.png"
        image.save(path)
        print(path)
