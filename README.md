# bugaled
My personal PC leds controller. Feel free to try to use it for yourself as well.

## Setup
1. Extract [OpenRGB](https://openrgb.org) 1.1 or newer to `C:\work\OpenRGB`. bugaled starts it and writes its settings.
2. Stop the `CorsairService` Windows service and set it to manual. OpenRGB shares a lock with it, so the CPU cooler lights stop again and again while it runs.
3. Run `py -m pip install -r requirements.txt`.
4. Run `py bugaled\main.py`.
