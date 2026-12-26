"""Count English vowels regardless of case."""

print(sum(letter in "aeiou" for letter in input().lower()))
