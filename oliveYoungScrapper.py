import csv
import time
import random
import re
import os
import ssl
from datetime import datetime
from typing import Optional
import math
import time


# macOS SSL 문제 방지
ssl._create_default_https_context = ssl._create_unverified_context

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup

#robots.txt 준수를 위한 모듈
import urllib.parse
import urllib.robotparser


class OliveYoungGlobalScraper:
    """Olive Young Global K-Beauty 통합 크롤러"""

    BASE_URL = "https://global.oliveyoung.com"
    SEARCH_QUERY = "K-beauty"
    MAX_PRODUCTS = 500
    MAX_REVIEWS_PER_PRODUCT = 100
    DEBUG_PORT = 9222

    #robots.txt 준수를 위한 코드
    robotUrl = urllib.parse.urljoin(BASE_URL, "/robots.txt")
    #print(robotUrl)
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(robotUrl)
    rp.read()

    # --- [모든 곳에서 Allow: / 를 제거하는 로직] ---

    # 방법 1: 일반 엔트리 리스트 순회하며 삭제
    if rp.entries:
        for entry in rp.entries:
            entry.rulelines = [line for line in entry.rulelines if not (line.allowance and line.path == "/")]

    # 방법 2: User-agent: * 가 저장되는 default_entry의 /를 삭제
    if rp.default_entry:
        # default_entry 안의 rulelines에서 Allow 이고 path가 '/'인 것을 필터링
        rp.default_entry.rulelines = [line for line in rp.default_entry.rulelines if not (line.allowance and line.path == "/")]
    
    #print(rp)
    #print("가능여부 : ",rp.can_fetch("*", "https://global.oliveyoung.com/delivery"))

    def __init__(self):
        self.driver = None
        self.reviews_data = []
        self.products_data = []

    def _init_driver(self):
        """기존 열려있는 디버그 크롬에 연결"""
        options = Options()
        options.add_experimental_option("debuggerAddress", f"127.0.0.1:{self.DEBUG_PORT}")
        try:
            self.driver = webdriver.Chrome(options=options)
            print(f"[INFO] Connected to Chrome on port {self.DEBUG_PORT}")
        except Exception as e:
            print(f"[ERROR] 크롬 연결 실패: {e}. 반드시 9222 포트로 크롬을 먼저 실행하세요.")
            raise

    def _random_delay(self, min_sec=2, max_sec=4):
        time.sleep(random.uniform(min_sec, max_sec))

    def _parse_date(self, date_str: str) -> str:
        """날짜 형식을 YYYY-MM-DD로 변환"""
        if not date_str:
            return datetime.now().strftime("%Y-%m-%d")
        try:
            # 케이스 1: "Dec 24, 2025" (영어권)
            if "," in date_str:
                return datetime.strptime(date_str, "%b %d, %Y").strftime("%Y-%m-%d")
            # 케이스 2: "2025.12.24"
            clean_date = re.sub(r'[^0-9.]', '', date_str)
            if "." in clean_date:
                return clean_date.replace(".", "-")
        except:
            pass
        return date_str

    def collect_product_urls(self) -> list[str]:
        """'More' 버튼을 클릭하며 제품 상세 페이지 링크 수집 (5초 지연 반영)"""
        product_urls = []
        search_url = f"{self.BASE_URL}/display/search?query={self.SEARCH_QUERY}"
        print(f"[INFO] 검색 페이지 접속: {search_url}")
        self.driver.get(search_url)
        
        # 첫 페이지 로딩 대기
        time.sleep(5) 

        while len(product_urls) < self.MAX_PRODUCTS:
            # 1. 현재 화면에 로드된 모든 제품 상세 링크 추출
            soup = BeautifulSoup(self.driver.page_source, "html.parser")
            links = soup.select('a[href*="/product/detail"]')
            
            for a in links:
                href = a.get('href')
                if not href: continue
                full_url = href if href.startswith("http") else self.BASE_URL + href
                if full_url not in product_urls:
                    product_urls.append(full_url)
                if len(product_urls) >= self.MAX_PRODUCTS: break

            print(f"[INFO] 현재 수집된 제품 수: {len(product_urls)}개")
            
            if len(product_urls) >= self.MAX_PRODUCTS:
                break

            # 2. 'More' 버튼 처리
            try:
                # 확인된 클래스명: btn btn-page-more
                more_button = self.driver.find_element(By.CSS_SELECTOR, "button.btn.btn-page-more")
                
                # 버튼 텍스트 확인 (예: "More (1 / 4)")
                button_text = more_button.text
                
                # 마지막 페이지 도달 확인 (예: "4 / 4")
                nums = re.findall(r'\d+', button_text)
                if len(nums) == 2 and nums[0] == nums[1]:
                    print(f"[INFO] 모든 제품 로드 완료 ({button_text})")
                    break

                # 버튼 위치로 스크롤
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", more_button)
                time.sleep(1) # 스크롤 후 안정화 대기

                # 버튼 클릭
                self.driver.execute_script("arguments[0].click();", more_button)
                print(f"[INFO] 'More' 버튼 클릭 완료 ({button_text}). 5초간 대기합니다...")
                
                # 5초 고정 지연
                time.sleep(5) 
                
            except Exception as e:
                print(f"[INFO] 더 이상 클릭할 'More' 버튼이 없습니다. (수집 종료)")
                break

        print(f"[SUCCESS] 총 {len(product_urls)}개의 URL 수집을 마쳤습니다.")
        return product_urls

    def scrape_product_and_reviews(self, url: str):
        """제품 상세 정보 및 리뷰 수집"""

        # --- [ robots.txt 준수 체크 로직 추가 ] ---
        # self.rp에 이미 로드된 RobotFileParser 객체가 있다고 가정합니다.
        if hasattr(self, 'rp'):
            #print(self.rp)
            if not self.rp.can_fetch("*", url):
                print(f"⚠️ 접근 제한 알림: '{url}'은(는) robots.txt 규칙에 따라 크롤링이 불가능한 경로입니다.")
                return  # 데이터를 수집하지 않고 즉시 종료
        # ------------------------------------------


        try:
            self.driver.get(url)
            self._random_delay(5, 7)
            
            # 메타데이터 로딩을 위해 상단 스크롤
            self.driver.execute_script("window.scrollTo(0, 400);")
            time.sleep(2)

            soup = BeautifulSoup(self.driver.page_source, "html.parser")
            
            # 1. 상품명 (강력한 추출 로직)
            p_name = self.driver.title.split('|')[0].strip()
            if not p_name or "OLIVE YOUNG" in p_name:
                name_elem = soup.select_one(".prd_name, h2.tit, .product-detail__name")
                p_name = name_elem.get_text(strip=True) if name_elem else "Unknown Product"

            # 2. 브랜드명
            brand_elem = soup.select_one("#prdtDetailApp > div.main > div.contents-sub > div.prd-detail-wrap > div.prd-detail-content > div.prd-detail-title > div.prd-brand-info > h3 > a")
            brand = brand_elem.get_text(strip=True) if brand_elem else "N/A"

            # 3. 가격
            price_elem = soup.select_one("#prdtDetailApp > div.main > div.contents-sub > div.prd-detail-wrap > div.prd-detail-content > div.prd-price-info > dl > dd")
            price = re.sub(r'[^\d.]', '', price_elem.get_text(strip=True)) if price_elem else "0"

            # 4. 평균 평점
            rating_elem = soup.select_one("#prdtDetailApp > div.main > div.contents-sub > div.prd-detail-wrap > div.prd-detail-content > div.prd-detail-title > div.badge-and-review > dl > dt > span")
            avg_rating = re.sub(r'[^\d.]', '', rating_elem.get_text(strip=True)) if rating_elem else "0"

            # 5. 리뷰 카운트
            count_elem = soup.select_one("#prdtDetailApp > div.main > div.contents-sub > div.prd-detail-wrap > div.prd-detail-content > div.prd-detail-title > div.badge-and-review > dl > dd > a > span")
            review_count = re.sub(r'[^\d]', '', count_elem.get_text(strip=True)) if count_elem else "0"

            ingredients = "N/A"
            try:
                # data-testid 속성으로 버튼 찾기
                info_button = self.driver.find_element(By.CSS_SELECTOR, '[data-attr="PD_specificItemPopup_click"]')
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", info_button)
                time.sleep(1)
                self.driver.execute_script("arguments[0].click();", info_button)
                
                time.sleep(3) # 모달 로딩 대기
                
                info_soup = BeautifulSoup(self.driver.page_source, "html.parser")
                info_table = info_soup.select_one("#descTbody")
                
                if info_table:
                    temp_details = {}
                    for row in info_table.find_all("tr"):
                        th, td = row.find("th"), row.find("td")
                        if th and td:
                            temp_details[th.get_text(strip=True).lower()] = td.get_text(strip=True)
                    
                    # 'ingredients' 키워드가 포함된 항목 추출
                    ingredients = next((v for k, v in temp_details.items() if 'ingredients' in k), "N/A")

                close_btn = None
                try:
                    # 방법 1: 클래스명으로 찾기
                    close_btn = self.driver.find_element(By.CSS_SELECTOR, "#modalSpecItemInformation > div.modal-dialog.modal-melg > div > div.modal-header > button")
                except:
                    # 방법 2: 텍스트 기반 XPath (더 강력함)
                    close_btn = self.driver.find_element(By.XPATH, "//button[contains(., 'close popup')]")

                if close_btn:
                    # 버튼이 다른 요소에 가려져 있을 수 있으므로 스크립트로 클릭 실행
                    self.driver.execute_script("arguments[0].click();", close_btn)
                    print("     [INFO] 'X' 버튼 클릭으로 모달을 닫았습니다.")
                    
                    # 창이 완전히 사라지도록 대기
                    time.sleep(1.5)

            except Exception as e:
                print(f"     [WARNING] 성분 정보 수집 실패: {e}")

            # 제품 데이터 저장
            self.products_data.append({
                "product_name": p_name,
                "brand": brand,
                "price": price,
                "avg_rating": avg_rating,
                "review_count": review_count,
                "ingredients": ingredients,
                "bought_last_month": "N/A",
                "url": url
            })

            print(f"   - 📦 {p_name[:40]}... (Brand: {brand}, Price: {price})")

            # 6. 리뷰 수집 (중복 방지 및 More 버튼 연동)
            collected_reviews = 0
            # 중복 체크를 위한 세트 (리뷰 텍스트의 앞부분 + 날짜 조합)
            seen_reviews = set() 

            while collected_reviews < self.MAX_REVIEWS_PER_PRODUCT:
                self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.4);")
                time.sleep(2)
                
                curr_soup = BeautifulSoup(self.driver.page_source, "html.parser")
                review_items = curr_soup.select(".product-review-unit")
                
                if not review_items: 
                    print("     (No reviews found on this page)")
                    break

                new_count_in_this_loop = 0
                for item in review_items:
                    # [데이터 추출 부분]
                    r_text_elem = item.select_one(".review-unit-cont-comment")
                    review_text = r_text_elem.get_text(strip=True) if r_text_elem else ""
                    if not review_text: continue

                    r_date_elem = item.select_one(".review-write-info-date")
                    raw_date = r_date_elem.get_text(strip=True) if r_date_elem else ""
                    
                    # 중복 확인용 키 생성 (텍스트 일부 + 날짜)
                    review_id = f"{review_text[:50]}_{raw_date}"
                    
                    # 이미 수집한 리뷰라면 건너뜀
                    if review_id in seen_reviews:
                        continue
                    
                    if collected_reviews >= self.MAX_REVIEWS_PER_PRODUCT: break

                    # [별점 및 피부 정보 파싱]
        
                    filled_left = item.select(".review-star-rating .wrap-icon-star .icon-star.left.filled")
                    filled_right = item.select(".review-star-rating .wrap-icon-star .icon-star.right.filled")
                    
                    # 총 조각 개수 합산 후 0.125를 곱해 5점 만점으로 변환(별의 개수가 15개를 평균내는 구조고 절반 별이 표기가 안되는 거 같음.)
                    rating = (len(filled_left) + len(filled_right)) * 0.125
                    
                    
                    print(f"DEBUG - 별점: {rating} (L:{len(filled_left)}, R:{len(filled_right)})")


                    # [리뷰 루프 시작점 내부]
                    # 각 리뷰마다 독립적으로 초기화
                    skin_tone, skin_type, skin_concern = "N/A", "N/A", "N/A"
                    
                    # .user-skin-data 영역이 있는지 확인
                    skin_area = item.select_one(".user-skin-data")
                    if skin_area:
                        # dl 태그들을 하나씩 검사
                        for dl in skin_area.find_all("dl"):
                            dt = dl.find("dt")
                            dd = dl.find("dd")
                            
                            if dt and dd:
                                label = dt.get_text(strip=True)
                                value = dd.get_text(strip=True)
                                
                                # 조건문에서 데이터 할당
                                if "Tone" in label:
                                    skin_tone = value
                                elif "Type" in label:
                                    skin_type = value
                                elif "Concern" in label:
                                    skin_concern = value
                    
                    # 디버깅 출력 (데이터가 잘 들어오는지 실시간 확인)
                    #print(f"DEBUG: {skin_tone} | {skin_type} | {skin_concern}")

                    # 데이터 저장 및 상태 업데이트
                    self.reviews_data.append({
                        "product_name": p_name,
                        "review_text": review_text.replace("\n", " "),
                        "rating": rating,
                        "date": self._parse_date(raw_date),
                        "skin_type": skin_type,
                        "skin_concern": skin_concern,
                        "source": "oliveyoung"
                    })
                    
                    seen_reviews.add(review_id) # 수집 목록에 추가
                    collected_reviews += 1
                    new_count_in_this_loop += 1

                print(f"     [PROGRESS] 현재 수집된 고유 리뷰: {collected_reviews}개")

                # 7. 'More' 버튼 클릭
                try:
                    next_rev_btn = self.driver.find_element(By.CSS_SELECTOR, ".review-list-more-btn")
                    
                    btn_text = next_rev_btn.text
                    nums = re.findall(r'\d+', btn_text)
                    
                    if len(nums) == 2 and nums[0] == nums[1]:
                        print(f"     [INFO] 모든 리뷰 로드 완료")
                        break
                    
                    self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_rev_btn)
                    time.sleep(1)
                    self.driver.execute_script("arguments[0].click();", next_rev_btn)
                    
                    print(f"     [INFO] More 클릭. 5초 대기...")
                    time.sleep(5) 
                    
                except Exception:
                    break

        except Exception as e:
            print(f"   - [ERROR] {url} 수집 중 문제 발생: {e}")

    def save_results(self):
        """CSV 결과 저장"""
        os.makedirs("results", exist_ok=True)
        
        # 리뷰 저장
        if self.reviews_data:
            with open("results/oliveyoung_reviews.csv", "w", encoding="utf-8-sig", newline="") as f:
                fieldnames = ["product_name", "review_text", "rating", "date", "skin_type", "skin_concern", "source"]
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(self.reviews_data)
        
        # 제품 메타데이터 저장
        if self.products_data:
            with open("results/oliveyoung_products.csv", "w", encoding="utf-8-sig", newline="") as f:
                fieldnames = ["product_name", "brand", "price", "avg_rating", "review_count", "bought_last_month", "ingredients","url"]
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(self.products_data)
        
        print(f"\n[SUCCESS] 데이터 저장 완료 (results/ 폴더 확인)")

    def run(self):
        print("="*60)
        print("Olive Young Global K-Beauty Scraper")
        print("="*60)
        
        try:
            self._init_driver()
            urls = self.collect_product_urls()
            
            for idx, url in enumerate(urls, 1):
                print(f"\n[{idx}/{len(urls)}] 제품 상세 정보 및 리뷰 수집 중...")
                self.scrape_product_and_reviews(url)
                
                # 10개마다 데이터 유실 방지를 위해 자동 저장
                if idx % 10 == 0: self.save_results()
                
            self.save_results()
        except KeyboardInterrupt:
            print("\n사용자에 의해 중단되었습니다. 현재까지 데이터를 저장합니다.")
            self.save_results()
        except Exception as e:
            print(f"치명적 오류: {e}")
            self.save_results()

if __name__ == "__main__":
    start = time.time()
    scraper = OliveYoungGlobalScraper()
    scraper.run()
    end = time.time()

    print(f"{end - start:.5f} sec")