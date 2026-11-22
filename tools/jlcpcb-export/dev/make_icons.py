"""Draw the 24 px toolbar icons (a chip with an outgoing arrow). Usage: python dev/make_icons.py"""
from pathlib import Path

import wx


def draw(path: Path, fg: str, bg_alpha: int = 0) -> None:
    size = 24
    bmp = wx.Bitmap.FromRGBA(size, size, 0, 0, 0, bg_alpha)
    dc = wx.MemoryDC(bmp)
    gc = wx.GraphicsContext.Create(dc)
    colour = wx.Colour(fg)
    gc.SetPen(wx.Pen(colour, 2))
    gc.SetBrush(wx.TRANSPARENT_BRUSH)
    gc.DrawRectangle(4, 7, 11, 11)  # chip body
    for i in range(3):  # pins
        y = 9 + i * 3.5
        gc.StrokeLine(1, y, 4, y)
        gc.StrokeLine(15, y, 17, y)
    gc.StrokeLine(13, 4, 22, 4)  # arrow out to the fab
    gc.StrokeLine(22, 4, 22, 13)
    gc.StrokeLine(22, 4, 16, 10)
    dc.SelectObject(wx.NullBitmap)
    bmp.SaveFile(str(path), wx.BITMAP_TYPE_PNG)


if __name__ == "__main__":
    app = wx.App()
    root = Path(__file__).resolve().parent.parent
    draw(root / "icon.png", "#303030")
    draw(root / "icon-dark.png", "#e0e0e0")
    print("wrote icon.png, icon-dark.png")
