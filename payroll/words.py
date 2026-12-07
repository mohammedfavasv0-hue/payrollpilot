"""Amount in words for payslips."""
from payroll.salary import to_aed

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
        "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def number_words(number):
    """A whole number from 0 upwards, e.g. 2383 -> two thousand three hundred eighty-three."""
    if number < 20:
        return ONES[number]
    if number < 100:
        tens, one = divmod(number, 10)
        return TENS[tens] + (f"-{ONES[one]}" if one else "")
    for size, name in ((1_000_000_000, "billion"), (1_000_000, "million"),
                       (1_000, "thousand"), (100, "hundred")):
        if number >= size:
            count, rest = divmod(number, size)
            words = f"{number_words(count)} {name}"
            return f"{words} {number_words(rest)}" if rest else words


def amount_in_words(amount):
    amount = to_aed(amount)
    dirhams, fils = divmod(int(abs(amount) * 100), 100)
    words = f"{number_words(dirhams)} {'dirham' if dirhams == 1 else 'dirhams'}"
    if fils:
        words += f" and {number_words(fils)} fils"
    if amount < 0:
        words = f"minus {words}"
    return f"{words[0].upper()}{words[1:]} only"
