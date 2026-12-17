"""Optional real-browser end-to-end check against a fresh local demo database."""
import os
from playwright.sync_api import sync_playwright
url=os.getenv("SMOKE_URL","http://127.0.0.1:8000")
executable=os.getenv("CHROMIUM_PATH")
with sync_playwright() as p:
    launch={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage","--no-proxy-server","--no-zygote","--single-process"]}
    if executable:launch["executable_path"]=executable
    browser=p.chromium.launch(**launch)
    page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(url,wait_until="networkidle")
    page.get_by_role("button",name="Sign in",exact=True).click()
    page.get_by_role("heading",name="Revenue overview").wait_for(timeout=15000)
    page.locator(".metric").first.wait_for(timeout=10000)
    if os.getenv("SCREENSHOT_DIR"):page.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"],"scopeledger-dashboard.png"),full_page=True)
    print("Dashboard:",page.locator(".metric").all_inner_texts())
    page.get_by_role("button",name="View all").click()
    page.get_by_role("heading",name="Exception workbench").wait_for()
    page.locator("tbody tr").first.click()
    page.get_by_role("dialog").wait_for()
    page.get_by_role("button",name="Investigate evidence").click()
    page.get_by_text("Recommended next step",exact=True).wait_for(timeout=15000)
    if os.getenv("SCREENSHOT_DIR"):page.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"],"scopeledger-investigation.png"))
    page.get_by_placeholder("Document rationale and supporting evidence…").fill("Synthetic test review; verified activity and rate.")
    page.get_by_role("button",name="Start review").click()
    page.get_by_text("An independent reviewer must confirm or dismiss this case.").wait_for()
    page.get_by_role("button",name="Close case").click()
    page.get_by_role("button",name="Model evaluation").click()
    page.get_by_role("heading",name="Confusion matrix").wait_for(timeout=15000)
    page.get_by_role("button",name="Data workspace").click()
    page.get_by_role("button",name="Use example").click()
    page.get_by_role("button",name="Validate and import").click()
    page.get_by_text("1 records added; 0 duplicates safely skipped.").wait_for(timeout=15000)
    page.get_by_role("button",name="Contract intelligence").click()
    page.get_by_role("heading",name="Contract intelligence").wait_for()
    page.get_by_role("button",name="Use example").click()
    page.get_by_role("button",name="Extract draft").click()
    page.get_by_text("6 of 6 fields mechanically verified",exact=False).wait_for(timeout=15000)
    page.get_by_placeholder("SOW-999").fill("SOW-CI-SMOKE")
    page.get_by_placeholder("Reviewed contractual service description").fill("Cloud engineering delivery")
    page.get_by_text("I independently verified",exact=False).click()
    with page.expect_download() as download:
        page.get_by_role("button",name="Download reviewed CSV").click()
    assert download.value.suggested_filename=="reviewed-contract-draft.csv"
    if os.getenv("SCREENSHOT_DIR"):page.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"],"scopeledger-contract-intelligence.png"),full_page=True)
    page.get_by_role("button",name="Audit trail").click()
    page.get_by_text("data.imported",exact=True).wait_for()
    print("Browser workflow passed. JavaScript errors:",errors)
    assert not errors
    browser.close()
