import requests
from bs4 import BeautifulSoup as bs
url = "https://www.scrapethissite.com/pages/forms/"
soup =bs(requests.get(url).text, "html.parser")
table = soup.find("table")
print(table)