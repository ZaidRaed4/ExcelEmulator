import xlwings as xw

LEVELS = 4
STEP = 255 // (LEVELS - 1)
PALETTE_SIZE = LEVELS ** 3
GRAY_MAX = 255
COLOUR = "colour"
GRAY = "gray"
XL_NO_SELECTION = -4142
XL_CELL_VALUE = 1
XL_EQUAL = 3
XL_CONDITION_VALUE_NUMBER = 0
BLACK = 0
WHITE = 16777215


def palette_color(index):
    r = index // (LEVELS * LEVELS) * STEP
    g = index // LEVELS % LEVELS * STEP
    b = index % LEVELS * STEP
    return r + g * 256 + b * 65536


class Screen:
    def __init__(self, width=64, height=48, mode=COLOUR, pixel_size=8):
        if mode not in (COLOUR, GRAY):
            raise ValueError(f"mode must be {COLOUR!r} or {GRAY!r}")
        self.width = width
        self.height = height
        self.mode = mode
        self.app = xw.App(visible=True, add_book=False)
        self.book = self.app.books.add()
        self.sheet = self.book.sheets[0]
        self.sheet.name = "Screen"
        self.area = self.sheet.range((1, 1), (height, width))
        self.app.calculation = "manual"
        self.app.screen_updating = False
        try:
            self._size_cells(pixel_size)
            self._apply_colours()
            self._hide_chrome()
            self._lock()
        finally:
            self.app.screen_updating = True

    @property
    def max_value(self):
        return PALETTE_SIZE - 1 if self.mode == COLOUR else GRAY_MAX

    def _size_cells(self, pixel_size):
        points = pixel_size * 0.75
        self.area.api.RowHeight = points
        columns = self.area.api.EntireColumn
        guess = 1.0
        for _ in range(4):
            columns.ColumnWidth = guess
            measured = self.sheet.range((1, 1)).api.Width
            if measured <= 0:
                break
            guess = max(0.1, guess * points / measured)
        columns.ColumnWidth = guess

    def _apply_colours(self):
        self.area.api.NumberFormat = ";;;"
        rules = self.area.api.FormatConditions
        rules.Delete()
        if self.mode == COLOUR:
            for index in range(PALETTE_SIZE):
                rule = rules.Add(Type=XL_CELL_VALUE, Operator=XL_EQUAL, Formula1=f"={index}")
                rule.Interior.Color = palette_color(index)
        else:
            scale = rules.AddColorScale(ColorScaleType=2)
            for position, value, color in ((1, 0, BLACK), (2, GRAY_MAX, WHITE)):
                point = scale.ColorScaleCriteria(position)
                point.Type = XL_CONDITION_VALUE_NUMBER
                point.Value = value
                point.FormatColor.Color = color

    def _hide_chrome(self):
        self.sheet.activate()
        window = self.app.api.ActiveWindow
        window.DisplayGridlines = False
        window.DisplayHeadings = False

    def _lock(self):
        self.sheet.api.Protect(UserInterfaceOnly=True)
        self.sheet.api.EnableSelection = XL_NO_SELECTION

    def draw(self, values):
        self.area.api.Value2 = tuple(tuple(row) for row in values)

    def test_pattern(self):
        if self.mode == GRAY:
            return [
                [(x + y) * GRAY_MAX // (self.width + self.height - 2) for x in range(self.width)]
                for y in range(self.height)
            ]
        side = round(PALETTE_SIZE ** 0.5)
        return [
            [(y * side // self.height) * side + (x * side // self.width) for x in range(self.width)]
            for y in range(self.height)
        ]

    def close(self):
        for step in (self.book.close, self.app.quit):
            try:
                step()
            except Exception:
                pass


if __name__ == "__main__":
    import sys

    screen = Screen(mode=sys.argv[1] if len(sys.argv) > 1 else COLOUR)
    screen.draw(screen.test_pattern())
