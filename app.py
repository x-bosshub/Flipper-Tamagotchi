import asyncio
import subprocess
import re
import os
import json
import threading
import time
from bleak import BleakScanner
from gpiozero import Button

# ไลบรารีสำหรับจอ OLED
from luma.core.interface.serial import i2c
from luma.core.render import canvas
from luma.oled.device import ssd1306

# ไลบรารีสำหรับไฟ RGB (WS2812B)
import board
import neopixel

# ==========================================
# ส่วนที่ 1: ระบบควบคุมแสงไฟ RGB
# ==========================================
class RGBController:
    def __init__(self):
        try:
            self.pixels = neopixel.NeoPixel(board.D12, 1, brightness=0.5, auto_write=False)
            self.active = True
            self.turn_off()
            print("[+] ระบบ RGB เริ่มทำงานเรียบร้อย")
        except Exception as e:
            print(f"[-] ไม่สามารถเริ่มระบบ RGB ได้ (อย่าลืมรันสคริปต์ด้วย sudo): {e}")
            self.active = False

    def turn_off(self):
        if self.active:
            self.pixels[0] = (0, 0, 0)
            self.pixels.show()

    def set_color(self, r, g, b):
        if self.active:
            self.pixels[0] = (r, g, b)
            self.pixels.show()

    def blink(self, r, g, b, times=3, delay=0.1):
        if not self.active: return
        for _ in range(times):
            self.set_color(r, g, b)
            time.sleep(delay)
            self.turn_off()
            time.sleep(delay)

# ==========================================
# ส่วนที่ 2: ระบบแฮกเกอร์และเน็ตเวิร์กมอนิเตอร์
# ==========================================
class NetworkMonitor:
    def __init__(self):
        # รายชื่อเซิร์ฟเวอร์หรือ IP อุปกรณ์ IoT ที่ต้องการมอนิเตอร์สถานะ
        self.targets = [
            {"name": "Router", "host": "192.168.1.1"},
            {"name": "WashLover", "host": "washlover.com"},
            {"name": "Google", "host": "8.8.8.8"}
        ]

    def check_all(self):
        results = []
        for t in self.targets:
            try:
                # ส่ง Ping 1 ครั้ง รอสูงสุด 1 วินาที
                output = subprocess.run(['ping', '-c', '1', '-W', '1', t['host']], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                is_up = (output.returncode == 0)
                results.append({"name": t['name'], "is_up": is_up})
            except Exception:
                results.append({"name": t['name'], "is_up": False})
        return results

class HackerScanner:
    def __init__(self, interface="wlan0"):
        self.interface = interface
        self.wifi_networks = []
        self.ble_devices = []

    def scan_wifi(self):
        self.wifi_networks = []
        try:
            result = subprocess.check_output(['sudo', 'iwlist', self.interface, 'scan'], stderr=subprocess.STDOUT)
            result = result.decode('utf-8', errors='ignore')
            
            ssids = re.findall(r'ESSID:"([^"]+)"', result)
            signals = re.findall(r'Signal level=(-\d+) dBm', result)
            addresses = re.findall(r'Address: (([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})', result)
            
            for i in range(len(ssids)):
                ssid = ssids[i] if ssids[i] else "Hidden Network"
                mac = addresses[i][0] if i < len(addresses) else "Unknown MAC"
                signal = signals[i] if i < len(signals) else "Unknown"
                
                if not any(net['mac'] == mac for net in self.wifi_networks):
                    self.wifi_networks.append({
                        "ssid": ssid,
                        "mac": mac,
                        "signal": int(signal) if signal != "Unknown" else -100
                    })
            
            self.wifi_networks = sorted(self.wifi_networks, key=lambda x: x['signal'], reverse=True)
            return self.wifi_networks
            
        except subprocess.CalledProcessError:
            return []
        except Exception:
            return []

    async def scan_ble(self, timeout=5.0):
        self.ble_devices = []
        try:
            devices = await BleakScanner.discover(timeout=timeout, return_adv=True)
            for device, adv_data in devices.values():
                self.ble_devices.append({
                    "name": device.name if device.name else "Unknown Device",
                    "address": device.address,
                    "rssi": adv_data.rssi if adv_data.rssi is not None else -100
                })
            
            self.ble_devices = sorted(self.ble_devices, key=lambda x: x['rssi'], reverse=True)
            return self.ble_devices
            
        except Exception:
            return []

class IRBlaster:
    def __init__(self):
        self.is_ready = True

    def send_power_toggle(self, device_name="tv_samsung"):
        try:
            subprocess.run(['irsend', 'SEND_ONCE', device_name, 'KEY_POWER'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False

# ==========================================
# ส่วนที่ 3: State Machine ของสัตว์เลี้ยง
# ==========================================
class CyberPet:
    def __init__(self, name="Passport"):
        self.name = name
        self.level = 1
        self.xp = 0
        self.fullness = 100      
        self.happiness = 100     
        self.known_macs = set()  
        self.save_file = "pet_state.json"
        self.status_message = "Ready!"
        self.load_state()

    def load_state(self):
        if os.path.exists(self.save_file):
            try:
                with open(self.save_file, "r") as f:
                    data = json.load(f)
                    self.name = data.get("name", self.name)
                    self.level = data.get("level", 1)
                    self.xp = data.get("xp", 0)
                    self.fullness = data.get("fullness", 100)
                    self.happiness = data.get("happiness", 100)
                    self.known_macs = set(data.get("known_macs", []))
                self.status_message = "Loaded!"
            except Exception:
                self.status_message = "New Pet!"

    def save_state(self):
        data = {
            "name": self.name,
            "level": self.level,
            "xp": self.xp,
            "fullness": self.fullness,
            "happiness": self.happiness,
            "known_macs": list(self.known_macs)
        }
        try:
            with open(self.save_file, "w") as f:
                json.dump(data, f)
        except Exception:
            pass

    def add_xp(self, amount):
        self.xp += amount
        xp_needed = self.level * 50  
        if self.xp >= xp_needed:
            self.xp -= xp_needed
            self.level += 1
            self.status_message = f"LEVEL UP! (Lv.{self.level})"

    def tick(self):
        self.fullness = max(0, self.fullness - 5)
        self.happiness = max(0, self.happiness - 2)
        if self.fullness < 30:
            self.happiness = max(0, self.happiness - 5)
            self.status_message = "Hungry!"

    def process_scan_results(self, networks, ble_devices, rgb_controller):
        new_devices_found = 0
        
        for net in networks:
            mac = net['mac']
            if mac not in self.known_macs:
                self.known_macs.add(mac)
                new_devices_found += 1
                
        for ble in ble_devices:
            mac = ble['address']
            if mac not in self.known_macs:
                self.known_macs.add(mac)
                new_devices_found += 1

        if new_devices_found > 0:
            food_gained = new_devices_found * 2
            happiness_gained = new_devices_found * 2
            xp_gained = new_devices_found * 10
            
            self.fullness = min(100, self.fullness + food_gained)
            self.happiness = min(100, self.happiness + happiness_gained)
            self.add_xp(xp_gained)
            self.status_message = f"+{xp_gained} XP!"
            rgb_controller.blink(0, 255, 0, times=3, delay=0.15)
        else:
            self.status_message = "No targets."
            rgb_controller.blink(255, 120, 0, times=2, delay=0.3)
            
        self.save_state()

    def attack_appliance(self, ir_blaster, rgb_controller, target="tv_samsung"):
        if self.fullness < 15:
            self.status_message = "Too hungry!"
            rgb_controller.blink(255, 0, 0, times=2, delay=0.2)
            return
            
        self.status_message = "IR Attacking!"
        self.fullness -= 10  
        rgb_controller.blink(255, 0, 0, times=5, delay=0.05)
        
        success = ir_blaster.send_power_toggle(target)
        
        if success:
            self.happiness = min(100, self.happiness + 20)
            self.add_xp(30)
            self.status_message = "Hacked! +30 XP"
        else:
            self.happiness = max(0, self.happiness - 5)
            self.status_message = "Attack Failed."
            
        self.save_state()

    def run_diagnostics(self, monitor, rgb_controller):
        self.status_message = "Pinging..."
        # ระหว่างตรวจสอบเซิร์ฟเวอร์ ให้ไฟค้างเป็นสีม่วง (Magenta)
        rgb_controller.set_color(255, 0, 255) 
        
        results = monitor.check_all()
        
        down_count = 0
        up_count = 0
        for r in results:
            if r['is_up']: up_count += 1
            else: down_count += 1
            
        rgb_controller.turn_off()
        
        if down_count > 0:
            self.status_message = f"Alert: {down_count} Down!"
            self.happiness = max(0, self.happiness - 10)
            # ถ้าระบบล่ม ไฟแดงกระพริบเตือนภัย
            rgb_controller.blink(255, 0, 0, times=4, delay=0.1) 
        else:
            self.status_message = f"All {up_count} ONLINE!"
            self.add_xp(20)
            # ถ้าระบบปกติ ไฟกระพริบสีฟ้าอมเขียว (Cyan)
            rgb_controller.blink(0, 255, 255, times=3, delay=0.1) 
            
        self.save_state()

    def get_face(self):
        if self.happiness > 70 and self.fullness > 50:
            return "( ^ _ ^ )"
        elif self.happiness < 30 or self.fullness < 30:
            return "( T _ T )"
        else:
            return "( - _ - )"

# ==========================================
# ส่วนที่ 4: ระบบทำงานเบื้องหลัง
# ==========================================
def single_scan_worker(scanner, pet, rgb_controller):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    pet.status_message = "Scanning..."
    rgb_controller.set_color(0, 0, 255) 
    
    scanner.scan_wifi()
    loop.run_until_complete(scanner.scan_ble(timeout=4.0))
    
    rgb_controller.turn_off() 
    pet.process_scan_results(scanner.wifi_networks, scanner.ble_devices, rgb_controller)

# ==========================================
# ส่วนที่ 5: การตั้งค่าฮาร์ดแวร์และลูปหลัก (Main)
# ==========================================
def main():
    try:
        serial_bus = i2c(port=1, address=0x3C)
        device = ssd1306(serial_bus) 
        print("[+] เชื่อมต่อหน้าจอ OLED สำเร็จ!")
    except Exception as e:
        print(f"[-] ไม่สามารถเชื่อมต่อหน้าจอ I2C ได้: {e}")
        return

    scanner = HackerScanner(interface="wlan0")
    monitor = NetworkMonitor()
    ir = IRBlaster()
    rgb = RGBController()
    pet = CyberPet(name="BOSSS")

    try:
        btn_action = Button(13, pull_up=True, bounce_time=0.2)
        joy_center = Button(6, pull_up=True, bounce_time=0.2)
        joy_up     = Button(17, pull_up=True, bounce_time=0.2)
        joy_down   = Button(18, pull_up=True, bounce_time=0.2)
        joy_left   = Button(22, pull_up=True, bounce_time=0.2)
        joy_right  = Button(23, pull_up=True, bounce_time=0.2)

        joy_center.when_pressed = lambda: pet.attack_appliance(ir, rgb, target="tv_samsung")
        btn_action.when_pressed = lambda: threading.Thread(target=single_scan_worker, args=(scanner, pet, rgb), daemon=True).start()
        
        # ผูกปุ่มดันขึ้น (Joy Up) ให้สั่งรันตรวจสอบเซิร์ฟเวอร์
        joy_up.when_pressed = lambda: threading.Thread(target=pet.run_diagnostics, args=(monitor, rgb), daemon=True).start()
        
        joy_down.when_pressed  = lambda: setattr(pet, 'status_message', "Looking Down!")
        joy_left.when_pressed  = lambda: setattr(pet, 'status_message', "Looking Left!")
        joy_right.when_pressed = lambda: setattr(pet, 'status_message', "Looking Right!")
        
        print("[+] เริ่มต้นระบบปุ่มกด LeafHAT สำเร็จ")
    except Exception as e:
        print(f"[-] ข้อผิดพลาดระบบปุ่มกด GPIO: {e}")

    last_tick_time = time.time()
    print("=== เริ่มการทำงาน Flipper-Tamagotchi OS (OLED + RGB + Watchdog Mode) ===")
    
    while True:
        current_time = time.time()
        
        if current_time - last_tick_time >= 10:
            pet.tick()
            last_tick_time = current_time

        with canvas(device) as draw:
            draw.text((0, 0), f"{pet.name} Lv:{pet.level}", fill="white")
            draw.text((75, 0), f"XP:{pet.xp}", fill="white")
            
            draw.text((0, 15), "F:", fill="white")
            draw.rectangle((15, 17, 85, 23), outline="white")
            if pet.fullness > 0:
                bar_width = int((pet.fullness / 100) * 70)
                draw.rectangle((15, 17, 15 + bar_width, 23), fill="white")
            draw.text((90, 14), f"{pet.fullness}%", fill="white")

            draw.text((0, 27), "H:", fill="white")
            draw.rectangle((15, 29, 85, 35), outline="white")
            if pet.happiness > 0:
                bar_width = int((pet.happiness / 100) * 70)
                draw.rectangle((15, 29, 15 + bar_width, 35), fill="white")
            draw.text((90, 26), f"{pet.happiness}%", fill="white")

            draw.text((35, 38), pet.get_face(), fill="white")
            draw.text((0, 50), f"> {pet.status_message}", fill="white")

        time.sleep(0.1)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[*] ปิดระบบ Flipper-Tamagotchi อย่างปลอดภัย")
