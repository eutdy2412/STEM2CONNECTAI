from pathlib import Path as pl


#Actual tests

p = pl(__file__).parent.parent/"books/11rangi/Мэдээллийн технологи"
for i in p.iterdir():
    print(i)
