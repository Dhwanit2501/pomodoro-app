"""Optional break-only IMU sampling. Failure never stops the timer."""
import asyncio
import logging
import math
import time

async def motion_loop(app, lapis):
    app.sand_gravity = (0.0, 1.0)
    app.sand_motion_available = False
    active_session=None
    while True:
        try:
            if not (app.visible and app.phase != 'focus' and app.state == 'running'):
                await asyncio.sleep(.2)
                continue
            session=(app.phase,app.sessions)
            if session!=active_session:
                app.sand_gravity=(0.,1.)
                active_session=session
            # Mount matrix maps sensor axes into device coordinates. Screen-axis
            # signs still need physical left/right verification on the device.
            matrix = [float(v.strip()) for v in (await lapis.imu.mount_matrix()).replace(';', ',').split(',')]
            if len(matrix) != 9: raise ValueError('Invalid IMU mount matrix')
            async with lapis.imu.claim(20):
                logging.info('sand: IMU active for break')
                baseline=None
                warmup=time.monotonic()
                last_toss=warmup
                while app.visible and app.phase != 'focus' and app.state == 'running':
                    a = await asyncio.wait_for(lapis.imu.accel(), 1)
                    v = [sum(matrix[r*3+c]*a[c] for c in range(3)) for r in range(3)]
                    stamp=time.monotonic()
                    if baseline is None:baseline=list(v)
                    residual=[v[i]-baseline[i] for i in range(3)]
                    kick=math.sqrt(sum(c*c for c in residual))
                    # High-pass acceleration includes forward/back impulses.
                    # Warmup/cooldown and a minimum threshold suppress noise.
                    if kick>.65 and stamp-warmup>.5 and stamp-last_toss>1.0:
                        app.sand_toss=(stamp,min(1.,kick/2.))
                        last_toss=stamp
                        logging.info('sand: toss impulse %.2fg',kick)
                    baseline=[baseline[i]*.85+v[i]*.15 for i in range(3)]
                    if kick>.35:
                        app.sand_motion_available=True
                        await asyncio.sleep(.02)
                        continue # A jerk should launch grains, not rotate gravity.
                    # Accelerometer measures support force, opposite gravity.
                    # Physical tilt test confirmed both screen axes reversed.
                    gx, gy = v[0], -v[1]
                    magnitude = math.hypot(gx, gy)
                    if magnitude<.055:
                        # Flat on a table: normal gravity is into the screen.
                        # Use virtual screen-down gravity, not the last tilt.
                        gx,gy=0.,1.
                    else:
                        gx, gy = gx/magnitude, gy/magnitude
                    oldx, oldy = app.sand_gravity
                    # Smooth angle, not vector magnitude: opposite vectors
                    # must not collapse through zero and suddenly flip.
                    old_angle=math.atan2(oldy,oldx)
                    target=math.atan2(gy,gx)
                    delta=(target-old_angle+math.pi)%(2*math.pi)-math.pi
                    angle=old_angle+max(-.45,min(.45,delta*.55))
                    app.sand_gravity = (math.cos(angle),math.sin(angle))
                    app.sand_motion_available = True
                    await asyncio.sleep(.02)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            app.sand_motion_available = False
            logging.warning('sand: IMU unavailable; keeping normal break animation: %s', error)
            await asyncio.sleep(5)
