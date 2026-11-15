import requests
from bs4 import BeautifulSoup as bs
url = "https://www.scrapethissite.com/pages/forms/"
soup =bs(requests.get(url).text, "html.parser")
table = soup.find("table")
rows = table.find_all("tr")
nsearch = input("Enter the team name you are looking to see").strip()
for row in rows[1:]:
    team_name = (row.find_all("td")[0]).text.strip()
    year = (row.find_all("td")[1]).text.strip()
    wins = (row.find_all("td")[2]).text.strip()
    losses = (row.find_all("td")[3] ).text.strip()
    Win_per = (row.find_all("td")[5]).text.strip()
    goals_for = (row.find_all("td")[6]).text.strip()
    goals_against = (row.find_all("td")[7]).text.strip()
    difference_in_goals = (row.find_all("td")[8]).text.strip()
    wlratio = int(wins)
    if nsearch == team_name:
        print("Year: ", year,  "\nWins: ", wins, "\nLosses: ", losses, "\n Goals FOR: ", goals_for, "\n Goals Against: ", goals_against)