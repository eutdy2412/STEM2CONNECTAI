import requests
from bs4 import BeautifulSoup as bs
from pathlib import Path
import re
import time

url = "https://econtent.edu.mn/book"
grades = "rangi"
science_subjects = ["Мэдээллийн технологи", "Биологи", "Хими", "Физик"]
social_studies_subjects = ["Нийгэм судлал", "Монголын түүх", "Газар зүй", "Газарзүй"]
namecheck = "https://econtent.edu.mn/content/"
BitsPerChunk = 8192
file_type = ".jpg"
def get_the_link(link):
    soup = bs(requests.get(link).text,"html.parser")
    download= soup.find("img").get("src").text.strip()
    return download




soup = bs(requests.get(url).text, "html.parser")
total_links = soup.find_all("a")

# index 29-30 is grade 10-11 books
for grade_links in total_links[29:31]:
    grade = total_links.index(grade_links) - 19
    grade_link = grade_links.get("href").strip()
    gsoup = bs(requests.get(grade_link).text, "html.parser")
    book_links = gsoup.find_all("li")

    for unfilterered_book_link in book_links:
        if not unfilterered_book_link.find("h2"):
            continue
        subject = unfilterered_book_link.find("h2").text
        if subject != "Биологи":
            subject = subject.strip().split()
            del subject[-1]
            subject = " ".join(subject)
        subject = subject.strip()

        if subject not in science_subjects and subject not in social_studies_subjects:
            continue

        book_links= unfilterered_book_link.find("a").get("href")
        print("grade:", grade, "subject:", subject)
        book_soup = bs(requests.get(book_links).text, "html.parser")
        scripts = book_soup.find("script", type = "text/javascript" ).text.strip()
        image_links = re.findall(r'https[^"]+\.jpg', scripts)
        #print (image_links)
        

        #Item Location Objects
        #/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/11rangi/Хими123.jpg
        #/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/{grade}{grades}/{subject}{pos}.jpg
        
        #Folder Location Object
        #/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/{grade}{grades}/{subject}
        
        #Location of the logs
        Log_location = Path("/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/{grade}{grades}/{subject}/Logs")
        for pos , image_link in enumerate(image_links):
            pos = str(pos)
            if len(pos) == 1:
                pos = f"00{pos}"
            elif len(pos) ==2:
                pos = f"0{pos}"
            #SAMPLE INPUTS
            # https:\/\/econtent.edu.mn\/content\/10rangi\/fizik\/pages\/fizik-258-0.jpg
            # https://econtent.edu.mn//content//10rangi//fizik//pages//fizik-258-0.jpg
            # https:\/\/econtent.edu.mn\/content\/11rangi\/fizik\/pages\/fizik-269-0.jpg
            # https://econtent.edu.mn//content//11rangi//fizik//pages//fizik-269-0.jpg
            
            image_download = get_the_link(image_link)
            r = requests.get(image_download, stream = True, timeout=10)
            status = r.status_code()
            if status == 200:
                item_location_object = Path("/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/{grade}{grades}/{subject}{pos}.jpg")
                item_location_object.touch("/Users/Robot/Desktop/STEM2CONNECTAI/Extracting the files/Runs/books/{grade}{grades}/{subject}{pos}.jpg")
                with open(item_location_object,"wb") as f: 
                    for chunk in r.iter_content(BitsPerChunk):
                        f.write(chunk)


            else:
                with open(Log_location, "ab") as l:
                    l.write("grade:" ,grade, "status:", status,"Image download:", image_download)