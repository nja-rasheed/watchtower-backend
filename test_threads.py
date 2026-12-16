from concurrent.futures import ThreadPoolExecutor
import time

def worker_func(item):
    print(f"This item is: {item}")
    time.sleep(2)
    print(f"Waited 2 seconds in the item: {item}")

def test_worker_func(item):
    print("Test Worker function started...")
    time.sleep()
items = ["Apple", "Orange", "Banana", "Pineapple", "Pomogranate"]

with ThreadPoolExecutor(max_workers=4) as executor:
    executor.map(worker_func, items)