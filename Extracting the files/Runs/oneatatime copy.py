from bs4 import BeautifulSoup as bs
import time
from pathlib import Path
import re
import requests

url = "https://econtent.edu.mn/book"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
# * Better Comments extension: https://marketplace.visualstudio.com/items?itemName=lovebird.better-comments-enhanced


# * Fetch the book listing and collect its links.
soup = bs(requests.get(url).text,"html.parser")
links = soup.find_all("a")

# ? Sample: the grade 10 page is at links[29].

# // print(links[29].get("href"))

# * Open the grade 10 page and collect its book links.

grade_soup = bs(requests.get(links[29].get("href").strip()).text,"html.parser")
grade_links = grade_soup.find_all("a")
grade = 10

# ? Sample-page layout note: the last 2 links and first 32 lines are not needed.

# ? Test sample: Physics 10, book-link index 35, ID 258.
# * Read the displayed book title.
grade_book_name = grade_soup.find_all("h2")[34-32].text.strip()
# * Remove digits from the title to form the folder name.
grade_book_name = re.sub(r"\d+", "", grade_book_name).strip()
print(grade_book_name)
# // print("grade 10 book filtered name:", grade_book_name)


# * Select the sample book's access link.
grade_book_access_link = grade_links[35].get("href").strip()

# // print("physics book link:", grade_book_access_link)

# * Open the selected book page.
grade_book_soup = bs(requests.get(grade_book_access_link).text, "html.parser")

# * Find the script containing the page-image data.
grade_book_uncleaned_json_file = grade_book_soup.find("script",  type="text/javascript")

# // print(grade_book_uncleaned_json_file)

# * Split the script text around the JSON array brackets.
grade_book_json_files_list = re.split(r"[\[\]]", grade_book_uncleaned_json_file.text)
# // print(grade_book_json_files_list[1])


# * Extract the comma-separated image links from the JSON array.
grade_book_page_download_links_unfiltered_list = grade_book_json_files_list[1]
grade_book_page_download_links_list = grade_book_page_download_links_unfiltered_list.split(",")

# ? Test sample: download the book's pages one at a time.


for page_count, i in enumerate(grade_book_page_download_links_list):
    single_page_link = i[8:-2]
    if len(str(page_count)) == 1:
        page_number = f"00{page_count}"
    elif len(str(page_count)) == 2:
        page_number = f"0{page_count}"
    elif len(str(page_count)) >= 3:
        page_number = page_count

    # * Convert escaped slashes into normal URL slashes.
    cleaned_single_page_link = single_page_link.replace("\\/", "/")
    # // print(cleaned_single_page_link)
    print(single_page_link)
    # * Download the current page image.
    r = requests.get(cleaned_single_page_link, timeout = 15)
    if r.status_code != 200:
        print("ERROR THE SERVER SENT US NOTHING")
    else:
        the_actual_jpg = r.content
        file_container = Path(f"/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books/{grade}rangi/{grade_book_name}")
        Path.mkdri(file_container)
        file_location = Path(f"{file_container}/{page_number}.jpg")
        with open(file_location, "+wb") as f:
            f.write(r.content)