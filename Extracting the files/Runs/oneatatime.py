from bs4 import BeautifulSoup as bs
import time
from pathlib import Path
import re
import requests

url = "https://econtent.edu.mn/book"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
#https://marketplace.visualstudio.com/items?itemName=lovebird.better-comments-enhanced


# extract all the links from the url(https://econtent.edu.mn/book)
soup = bs(requests.get(url).text,"html.parser")
links = soup.find_all("a")

# grade10 = index29

# print(links[29].get("href"))

# Extracting all of the links from the grade10 sub dir

grade_soup = bs(requests.get(links[29].get("href").strip()).text,"html.parser")
grade_links = grade_soup.find_all("a")
grade = 10

#Last 2 links and the first 32 lines are not needed

#Using physcis as a test sample index = 35, name = Физик 10 id = 258
#EXTRACTING THE NAME
grade_book_name = grade_soup.find_all("h2")[34-32].text.strip()
#FILTERING THE NAME
grade_book_name = re.sub(r"\d+", "", grade_book_name).strip()
print(grade_book_name)
#print("grade 10 book filtered name:",grade_book_name)


# #EXTRACTING THE LINK
grade_book_access_link = grade_links[35].get("href").strip()

#print("physics book link:", grade_book_access_link)

#Making another soup for the link
grade_book_soup = bs(requests.get(grade_book_access_link).text, "html.parser")

#FINDING THE JSON FILE USING SCRIPT AND TYPE FILTER
grade_book_uncleaned_json_file = grade_book_soup.find("script",  type="text/javascript")

# print(grade_book_uncleaned_json_file)

#Filtering the JSON file
grade_book_json_files_list = re.split(r"[\[\]]", grade_book_uncleaned_json_file.text)
# print(grade_book_json_files_list[1])


#GETTING ALL OF THE JPGs AS STRINGS IN A LIST
grade_book_page_download_links_unfiltered_list = grade_book_json_files_list[1]
grade_book_page_download_links_list = grade_book_page_download_links_unfiltered_list.split(",")
single_page_link = grade_book_page_download_links_list[0][8:-2]


page_number = "000"



#CLEANING THE SINGLE LINK
cleaned_single_page_link = single_page_link.replace("\\/", "/")
# print(cleaned_single_page_link)

#DOWNLAODING A SINGLE IMAGE
r = requests.get(cleaned_single_page_link, timeout = 15)
if r.status_code != 200:
    print("ERROR THE SERVER SENT US NOTHING")
else:
    the_actual_jpg = r.content
    file_location = Path(f"/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books/{grade}rangi/{grade_book_name}/{page_number}.jpg")
    with open(file_location, "+wb") as f:
        f.write(r.content)