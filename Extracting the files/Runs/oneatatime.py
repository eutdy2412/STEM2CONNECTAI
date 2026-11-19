from bs4 import BeautifulSoup as bs
from pathlib import Path
import re
import requests

url = "https://econtent.edu.mn/book"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
grades = ["10", "11"]

# ? Fetch all of the links from book home page
soup = bs(requests.get(url).text,"html.parser")
texts = soup.find_all("a")
links = []
for test_index, i in enumerate(texts):
    name = i.text
    link = i.get("href")
    links.append(link)
    if "р анги" in name:
        for j in grades:
            if j not in name:
                continue
            grade = re.sub(r"\D+", "", name)
            print("name:", name, "link:", link, "test_index:" , test_index)
            # * Grade 10 is at index 29

            # ? Fetching links from the selected grade pages

            grade_soup = bs(requests.get(links[test_index].strip()).text,"html.parser")
            grade_list_items = grade_soup.find_all("li")

            possible_book_links = []
            for grade_list_item in grade_list_items:
                combo = []
                grade_a = (grade_list_item.find("a"))
                grade_heading = (grade_list_item.find("h2"))
                
                if grade_heading == None or grade_heading == "" or not grade_heading:
                    continue

                # ? Structure --> combo = [grade_a,  grade_a_index,  grade_heading, grade_heading_index]
                combo.append(grade_a)
                combo.append(grade_heading)

                possible_book_links.append(combo)
            # //print(possible_book_links[0][1])
            # //print(type(possible_book_links[0][1]))

            # * Last 2 links and the first 32 lines are not needed

            # * Using physics as a name sample index = 35, name = Физик 10 id = 258
            # ? Fetching the book name

            for _ in possible_book_links:
                full_book_name = _[1].text
                # ? Cleaning the book name

                grade_book_name = re.sub(r"\d+", "", full_book_name).strip()
                # //print(type(grade_book_name))

                # ? Ignoring unneccessary subjects the books

                if grade_book_name not in science_subjects and grade_book_name not in social_subjects:
                    continue
                print(grade_book_name)
                # // print("grade 10 book filtered name:",grade_book_name)


                # ? Fetching the book link
                grade_book_access_link = _[0].get("href").strip()

                # // print("physics book link:", grade_book_access_link)

                # ? Declaring soup object for selected subject's book
                grade_book_soup = bs(requests.get(grade_book_access_link).text, "html.parser")

                # ? Fetching the json file
                grade_book_uncleaned_json_file = grade_book_soup.find("script",  type="text/javascript")

                # //print(grade_book_uncleaned_json_file)

                #?  Filtering the JSON file
                grade_book_json_files_list = re.split(r"[\[\]]", grade_book_uncleaned_json_file.text)
                # // print(grade_book_json_files_list[1])


                # ? Fetching jpg links in str form
                grade_book_page_download_links_unfiltered_list = grade_book_json_files_list[1]
                grade_book_page_download_links_list = grade_book_page_download_links_unfiltered_list.split(",")


                for page_count, i in enumerate(grade_book_page_download_links_list):
                    single_page_link = i[8:-2]
                    if len(str(page_count)) == 1:
                        page_number = f"00{page_count}"
                    elif len(str(page_count)) == 2:
                        page_number = f"0{page_count}"
                    elif len(str(page_count)) >= 3:
                        page_number = page_count

                    # ? Filteting page links
                    cleaned_single_page_link = single_page_link.replace("\\/", "/")
                    # // print(cleaned_single_page_link)
                    
                    # ? Fetching jpg from filtered link

                    r = requests.get(cleaned_single_page_link, timeout = 15)
                    
                    #? Status check
                    
                    if r.status_code != 200:
                        print("ERROR THE SERVER SENT US NOTHING")
                    else:
                        # ? Copying the jpg to file location
                        the_actual_jpg = r.content
                        file_container = Path(f"/Users/Robot/Desktop/Hackathons/STEM2CONNECTAI/books timeline/Extracted raw files/{grade}rangi/{grade_book_name}")
                        file_container.mkdir(exist_ok = True, parents= True)
                        file_location = Path(f"{file_container}/{page_number}.jpg")
                        if file_location.exists() == False:
                            with open(file_location, "+wb") as f:
                                f.write(r.content)
                                print("Successfully downlaoded", cleaned_single_page_link)
                        else:
                            print("THE FILE IS THERE WOOOHOOO" , cleaned_single_page_link)