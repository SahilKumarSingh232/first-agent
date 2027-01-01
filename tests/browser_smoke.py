"""Run against a running app. Requires Playwright and Edge or Playwright Chromium."""
import argparse
import os
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--url",default="http://localhost:8765")
    parser.add_argument("--edge",action="store_true")
    args=parser.parse_args()
    with sync_playwright() as p:
        options={"headless":True}
        if args.edge:
            options["executable_path"]=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        browser=p.chromium.launch(**options)
        context=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page=context.new_page()
        page.goto(args.url)
        page.get_by_text("Expense assistant",exact=True).wait_for(timeout=30000)
        page.get_by_text("Expense Table",exact=True).click()
        page.get_by_label("Description",exact=True).fill("Browser test lunch")
        page.get_by_label("Amount",exact=True).fill("250")
        page.get_by_role("button",name="Review expense").click()
        page.get_by_role("button",name="Confirm change").click(timeout=30000)
        page.get_by_text("Saved on this device.").wait_for(timeout=30000)
        page.reload()
        page.get_by_text("Expense assistant",exact=True).wait_for(timeout=30000)
        frame=next(f for f in page.frames if "device_storage" in f.url)
        stored=frame.evaluate("""async () => {
            const db=await database();
            return await new Promise((resolve,reject)=>{
                const r=db.transaction('snapshots').objectStore('snapshots').get('current');
                r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);
            });
        }""")
        assert stored["state"]["expenses"][0]["description"]=="Browser test lunch"
        frame.evaluate("""() => {
            window.originalPut=IDBObjectStore.prototype.put;
            IDBObjectStore.prototype.put=function(){throw new DOMException('Test quota failure','QuotaExceededError')};
        }""")
        page.get_by_text("Expense Table",exact=True).click()
        page.get_by_text("Add an expense",exact=True).click()
        page.get_by_label("Description",exact=True).first.fill("Retry test")
        page.get_by_label("Amount",exact=True).first.fill("20")
        page.get_by_role("button",name="Review expense").click()
        page.get_by_role("button",name="Confirm change").click(timeout=30000)
        page.get_by_role("button",name="Retry save").wait_for(timeout=30000)
        frame.evaluate("() => {IDBObjectStore.prototype.put=window.originalPut}")
        page.get_by_role("button",name="Retry save").click()
        page.get_by_text("Saved on this device.").wait_for(timeout=30000)
        page.get_by_text("Settings",exact=True).click()
        page.get_by_role("tab",name="Storage").click()
        page.get_by_text("Device storage",exact=True).wait_for(timeout=30000)
        page.get_by_role("button",name="Export JSON backup").wait_for()
        second=browser.new_context()
        other=second.new_page()
        other.goto(args.url)
        other.get_by_text("Expense assistant",exact=True).wait_for(timeout=30000)
        assert "Browser test lunch" not in other.locator("body").inner_text()
        second.close()
        context.close()
        browser.close()
    print("Mobile viewport, IndexedDB save/reload, export control and device isolation passed.")


if __name__=="__main__":
    main()
