"""This partial solution misses uppercase vowels."""

print(sum(letter in "aeiou" for letter in input()))
