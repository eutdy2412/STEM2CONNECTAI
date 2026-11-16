from bs4 import BeautifulSoup as bs
import time
from pathlib import Path
import re
import requests

url = "https://econtent.edu.mn/book"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]



# extract all the links from the url(https://econtent.edu.mn/book)
soup = bs(requests.get(url).text,"html.parser")
links = soup.find_all("a")

    # a temporary loop to see all the links from the url
    # for link in links:
    #     print(link.get("href"))
    # the 10rangi starts from 31th link so 30th index by my count
    # wrote a print function to test tghe claim
    # print(links[30])
    # the test output 11th grade so 10th grade is index 29

# grade10 = index29
# print(links[29].get("href"))
# Extracting all of the links from the grade10 sub dir
grade_10_soup = bs(requests.get(links[29].get("href").strip()).text,"html.parser")
grade_10_links = grade_10_soup.find_all("a")

#Last 2 links and the first 32 lines are not needed
# List of indexes and names and links
# for relative_index, grade_10_link in enumerate(grade_10_links[33:-2]):
#     grade_10_book_link = grade_10_link.get("href")
#     grade_10_book_name = grade_10_soup.find_all("h2")
#     print("index", grade_10_links.index(grade_10_link), "      name" , grade_10_book_name[relative_index].text, "link:", grade_10_book_link)

#Using physcis as a test sample index = 35, name = Физик 10 id = 258
#EXTRACTING THE NAME
grade_10_physics_book_name = grade_10_soup.find_all("h2")[34-32].text.strip()
#FILTERING THE NAME
grade_10_physics_book_name = re.sub(r"\d+", "", grade_10_physics_book_name)

#print("grade 10 book filtered name:",grade_10_physics_book_name)


# #EXTRACTING THE LINK
grade_10_physics_book_access_link = grade_10_links[35].get("href").strip()

#print("physics book link:", grade_10_physics_book_access_link)

#Making another soup for the link
grade_10_physics_soup = bs(requests.get(grade_10_physics_book_access_link).text, "html.parser")

#FINDING THE JSON FILE USING SCRIPT AND TYPE FILTER
grade_10_physics_book_unfiltered_json_file = grade_10_physics_soup.find("script",  type="text/javascript")

# print(grade_10_physics_book_unfiltered_json_file)

#Filtering the JSON file
grade_10_physics_book_json_files_list = re.split(r"[\[\]]", grade_10_physics_book_unfiltered_json_file.text)
# print(grade_10_physics_book_json_files_list[1])


#GETTING ALL OF THE JPGs AS STRINGS IN A LIST
grade_10_physics_book_page_download_links_unfiltered_list = grade_10_physics_book_json_files_list[1]
grade_10_physics_book_page_download_links_list = grade_10_physics_book_page_download_links_unfiltered_list.split(",")
single_page_link = grade_10_physics_book_page_download_links_list[0][8:-2]

#CLEANING THE SINGLE LINK
cleaned_single_page_link = single_page_link.replace("\\/", "/")
# print(cleaned_single_page_link)

#DOWNLAODING A SINGLE IMAGE
r = requests.get(cleaned_single_page_link, timeout = 15)
if r.status_code != 200:
    print("ERROR THE SERVER SENT US NOTHING")
else:
    the_actual_jpg = r.content
    file_container = Path("/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books/10rangi/Физик/000.jpg")
    with open(file_container, "+wb") as f:
        f.write(r.content)