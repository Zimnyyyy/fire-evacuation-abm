"""Common look of the thesis figures (one font and text size for all scripts).

Arial matches the thesis text; Liberation Sans has the same metrics and is used where Arial is
not installed. Titles are not drawn above the figures: in the thesis the caption under the
figure ("Rys. 7.x. ...") is the title.
"""
import matplotlib.pyplot as plt


def apply():
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": 10,
        "axes.titlesize": 10,
        "axes.labelsize": 10,
        "legend.fontsize": 9,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
    })
