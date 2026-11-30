---
date: 2026-11-30
categories:
  - python
tags:
  - python
---

[toc]

## 1, 协程

> 协程（Coroutine）是Python中处理高并发场景的强大工具，尤其在 I/O 密集型任务中表现出色。
>
> 协程是一种用户态的轻量级线程，它不像线程那样由操作系统调度，而是由程序自身控制，所以也叫微线程。

| 机制 | 调度者                  | 切换开销         | 资源共享            | 适用场景              | 核心优势              | **局限性**                                |
| ---- | ----------------------- | ---------------- | ------------------- | --------------------- | --------------------- | ----------------------------------------- |
| 进程 | 操作系统                | 极大(内核级)     | 完全隔离            | CPU密集型             | 利用多核              | 资源消耗大，数量有限。                    |
| 线程 | 操作系统                | 较大(内核级)     | 共享内存 (需加锁)   | I/O 密集型 (低并发)   | 共享地址空间          | 受GIL限制，且数量过多时调度和同步开销大。 |
| 协程 | 程序自身 **Event Loop** | 极小(函数调用级) | 共享内存 (无需加锁) | I/O 密集型 (极高并发) | 极高并发，高性能I/O。 | 需要与其配套的异步库或者线程池处理阻塞    |



|          | 触发切换的机制                                 | 谁做决策     | 上下文保存在哪      | 切回时机                    | 开销             |
| :------- | :--------------------------------------------- | :----------- | :------------------ | :-------------------------- | :--------------- |
| **进程** | 时钟中断/阻塞系统调用/抢占                     | 内核调度器   | 内核 PCB + 地址空间 | 调度器选中，恢复页表+寄存器 | 最大             |
| **线程** | 时钟中断/阻塞系统调用/抢占/yield               | 内核调度器   | 内核 TCB            | 调度器选中，恢复寄存器      | 较大（陷入内核） |
| **协程** | 显式 yield/await、运行时拦截的阻塞点、异步抢占 | 用户态运行时 | 用户态协程结构体    | 事件就绪，运行时恢复        | 最小（纯用户态） |



| 类型 | 谁负责切换 | 什么时候切换             |
| ---- | ---------- | ------------------------ |
| 进程 | 操作系统   | 操作系统调度             |
| 线程 | 操作系统   | 操作系统调度             |
| 协程 | 协程调度器 | 遇到主动让出执行权的地方 |

* 在Python 3.5+中，协程通过async和await关键字实现。

await是协程的灵魂，它用于暂停当前协程的执行，并等待一个可等待对象（Awaitable，通常是另一个协程或I/O操作）完成。

* 遇到await时：当前协程**让出CPU控制权**，进入“挂起”状态, 队列中其他任务开始执行。

* 事件循环（EventLoop）接管：它会去调度执行其他处于“就绪”状态的协程。

* 等待对象完成后：事件循环会把控制权交还给被挂起的协程，使其从await之后继续执行。



## 2, 协程的使用

> **"协程负责 IO 高并发，进程负责 CPU 并行，线程留给同步库桥接和简单场景"**——三者是配合关系，不是替代关系。

```python
任务是什么类型？
├─ CPU 密集（计算、推理、图像处理）
│   └─ 多进程 / ProcessPoolExecutor（协程无效）
├─ IO 密集
│   ├─ 高并发（成百上千连接/请求）
│   │   ├─ 有 async 库 → 协程 ✅
│   │   └─ 只有同步库 → 线程池 + to_thread 桥接，或换库
│   ├─ 低并发（几个~几十个任务）
│   │   └─ 线程足够，别过度设计 ✅
│   └─ 需要同时用多核
│       └─ 多进程 + 每进程协程（uvicorn workers 模式）
└─ 混合（IO + 计算）
    └─ 协程处理 IO + 把计算丢进 ProcessPoolExecutor
```

### 2.1, 为啥IO密集型多线程也可以, 还要选择协程呢

> 协程成本低, 轻松实现高并发, IO等待效率极高

| 维度         | 线程（threading）    | 协程（asyncio）    |
| :----------- | :------------------- | :----------------- |
| 每个单位内存 | ~8MB 栈（默认）      | ~几 KB             |
| 上下文切换   | 操作系统调度，微秒级 | 用户态，纳秒级     |
| 能开多少     | 几百~几千            | 几万~几十万        |
| 切换成本     | 高（陷入内核）       | 极低               |
| 数据竞争     | 需要锁               | 单线程内，天然无锁 |

### 2.2, 既然协程那么好, 为啥不直接取代IO多线程呢: 隐藏成本

> 尽量多用协程方向是没错的, 如果可以, 尽量多的使用, 实现IO的高性能
>
> 但是: 
>
> 因为协程编写成本高, 一个方法支持协程, 就需要它上游的所有方法都支持
>
> 一旦混入一个同步等待, 整个任务都会被迫等待
>
> 所以存在一些潜在的成本

#### ⚠️ 协程的隐藏成本（容易被忽略）

- **代码传染性**：一个函数变 `async`，调用链上游全得变 `async`

- **调试困难**：堆栈不直观、异常传播复杂、`asyncio` 的报错信息不友好

- **生态不完整**：不是所有库都有 async 版本，混用时要 `to_thread` 桥接

- **一个同步阻塞调用就全盘卡死**：比如不小心在协程里调了 `time.sleep(1)`，整个服务卡 1 秒

  - ```python
    @app.get("/student1/{id}")
    async def get_student1(id, name):
        print(f"{id}开始卡住...............")
        time.sleep(10) # 🔥🔥🔥: 这里会卡住main的整个loop???? 是的, 只要同步里有一个非协程方法, 就会卡住整个main方法, 导致其他方法也被会卡在loop里, 所有的异步方法都必须要卡住, 等待结束了才行继续请求...
        print(f"{id}结束...............")
        return {"id":id, "name":name}
    ```

### 2.3, python的异步和前端的异步以及java的异步IO

|                                     | 前端                                             | Python asyncio                                     |
| :---------------------------------- | :----------------------------------------------- | -------------------------------------------------- |
| **谁调度**                          | **浏览器内置事件循环**（你看不见）               | **`asyncio.run` 创建的 loop**（你显式管理）        |
| **异步操作在哪完成**                | **浏览器其他线程**（网络/定时器线程）            | **同一线程的 selector**（`epoll_wait`）            |
| **回调/协程在哪执行**               | **JS 主线程**（事件循环取回调）                  | **loop 所在线程**（loop 推进协程）                 |
| **你的代码在哪跑**                  | **始终主线程**                                   | **始终 loop 线程**                                 |
| **"等待"时主线程/loop**             | **主线程空闲**（等别的线程完成）                 | **loop 阻塞在 selector**（不占 CPU）               |
| **并发模型**                        | **事件驱动 + 任务队列**                          | **协程 + 就绪队列**                                |
| **谁管"多个任务"**                  | 浏览器事件循环                                   | 你的 loop                                          |
| **"跑完再跑asyncio.run后面的代码"** | ❌ 没有"跑完"概念，事件循环**一直跑**直到页面关闭 | ✅ `asyncio.run` 的 main 完成 → 返回 → 后面代码继续 |
|                                     |                                                  |                                                    |

| 维度         | **Java AIO (NIO.2)**                   | **Python asyncio (Linux 默认)**       |
| :----------- | :------------------------------------- | :------------------------------------ |
| **底层模型** | **真异步**（内核完成 I/O）             | **I/O 多路复用**（内核通知就绪）      |
| **谁搬数据** | **操作系统内核**                       | **应用程序自己**（在 `epoll` 通知后） |
| **通知时机** | I/O **完成后**                         | I/O **就绪时**                        |
| **平台依赖** | 强依赖 OS 异步设施（IOCP/io_uring）    | 依赖 `epoll`/`kqueue` 等多路复用器    |
| **线程模型** | 内部有线程池处理回调，但用户线程不阻塞 | **单线程**事件循环驱动一切            |

所以，虽然两者写起来都像“异步”，但 **Java AIO 是让操作系统替你干活，干完叫你；Python asyncio 是你自己盯着多个任务，哪个能动了就去处理一下**。



### 2.4, 协程使用代码

#### 2.4.1, 协程的代码1

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/7 18:23
# @Author  : daniel
# @File    : a02_coroutine.py
# @Project : daniel_learning_code

"""
Description: 协程函数的定义
"""
import asyncio

async def hello(name):
    print(f"{name} start downloading!")
    await asyncio.sleep(1)
    print(f"{name} end downloading!")

async def main1(name):
    await hello(name)

# 协程执行中：
#   ├─ 有就绪任务 → 事件循环在当前线程里推进它（占 CPU）
#   ├─ 协程遇到 await IO → 协程挂起，控制权交回 loop
#   │     ├─ loop 看还有没有别的就绪 Task
#   │     │     ├─ 有 → 继续跑别的（占 CPU）
#   │     │     └─ 没有 → loop 阻塞在 selector 上（线程挂起，不占 CPU）
#   │     └─ IO 就绪 / 定时器到 → OS 唤醒线程 → loop 恢复协程
#   └─ 所有任务完成 → loop 退出 → 线程继续执行 asyncio.run 后面的代码, 未完成前, 会一直阻塞当前线程
#
# 该协程流程（协程遇到 IO 阻塞就让出 CPU 做别的事；【所有任务都在等】时线程才阻塞）：
#
# t0: asyncio.run(main2())
#     队列 = [ Task(main2) ]
#     → loop 调度 main2，main2 开始执行（占 CPU）
#
# t1: main2 执行到第一个 gather
#     gather 把 hello(11)、hello(22) 包成 2 个 Task 入队（就绪，待调度）
#     队列 = [ Task(main2), Task(hello11), Task(hello22) ]
#     → main2 在 await gather 上挂起, hello11开始执行
#
# t2: loop 轮转调度：
#     —— hello11 执行            → 占 CPU
#     —— hello11 await sleep     → 挂起，让出 CPU
#     —— hello22 执行            → 占 CPU
#     —— hello22 await sleep     → 挂起，让出 CPU
#     —— main2 仍挂起（等 gather），三个 Task 全在等
#     → loop 阻塞在 selector 上，线程挂起，不占 CPU
#
# t3: hello11、hello22 都完成
#     gather 的 Future 完成 → 唤醒 main2
#     两个 hello Task 已 done，不再参与调度
#     队列 = [ Task(main2) ]
#
# t4: main2 恢复，执行到第二个 gather
#     gather 把 hello(33)、hello(44) 包成 2 个 Task 入队
#     队列 = [ Task(main2), Task(hello33), Task(hello44) ]
#     main2 又挂起
#
# t5: loop 轮转跑 hello33、hello44（并发），同 t2
#
# t6: 都完成 → 唤醒 main2 → main2 结束
#     队列 = [] → loop 无任务可跑 → 退出 → asyncio.run 返回, 跑后续代码
async def main2():
    await asyncio.gather(hello(11),hello(22)) # 遇到await,先把协程包成 Task 入队, 11任务, 22任务, 然后await让出cpu, main2队列中等待(11和22执行完才会重新就绪), 11任务开始执行, 11内部遇到await, 内部让出cpu, 然后是22执行, 22内部遇到await, 让出cpu, 接着11就绪后继续执行
    await asyncio.gather(hello(33),hello(44))
    # → hello(11)、hello(22) 在 gather 执行到的那一行才被包成 Task、才开始跑
    # gather先把函数包装成task, 然后再加入队列. 但是是再gather的时候才会包装

async def main3():
    task11 = asyncio.create_task(hello(11)) # ← 这一行：task11 已入队
    # 如果这里有个await sleep(1), 这里主线程会提前让出cpu, task11就会直接先开始执行...
    task22 = asyncio.create_task(hello(22)) # ← 这一行：task22 已入队
    await asyncio.gather(task11, task22)    # ← 这里await, 主线程让出cpu, 然后队列中11开始占用cpu跑, 然后11中如果没有await, 则直接跑完, 22占用

    task33 = asyncio.create_task(hello(33))
    task44 = asyncio.create_task(hello(44))
    await asyncio.gather(task33, task44)

if __name__ == '__main__':

    print("--------h1--------")
    hi1 = hello(1) # 🔥: 返回的是协程对象
    print(type(hi1))
    # asyncio.run() 在哪个线程调用，就在哪个线程里创建并运行这个 loop。
    # 这里是启动一个主进程的eventloop,
    asyncio.run(hi1) # 加入当前loop1的队列, 开始跑. 就一个

    print("--------h2--------")
    hi2 = hello(2)
    # 这里同上, 在主进程创建另外一个eventloop. 因为是同一个进程的不同的eventloop, 这个代码在后面, 需要等待前面的代码跑完, 这里才会开始
    asyncio.run(hi2)  # 这里就是另外一个loop了哈, loop2

    print("--------m1--------")
    m1 = main1(1)     # 多个协程, 必须需要有一个外层的
    asyncio.run(m1)   # 这里就是另外一个loop了哈, loop3, 队列中先加main, 遇到await, 把hello加入队列, 跑hello

    print("--------m2--------")
    m2 = main2()  # 多个协程, 必须需要有一个外层的
    asyncio.run(m2)

    print("--------m3--------")
    m3 = main3()  # 多个协程, 必须需要有一个外层的
    asyncio.run(m3)

    # hi3 = hello(3)
    # hi4 = hello(4)
    # asyncio.run(asyncio.gather(hi3, hi4)) # 这里是另外一个eventloop
```

#### 2.4.2, 协程的代码2

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/7 18:59
# @Author  : daniel
# @File    : a03_async_run.py
# @Project : daniel_learning_code

"""
Description: 协程的完整运行
"""
import asyncio
import time

async def func(name, delay):
    print(f"任务: {name}开始")

    # await asyncio.sleep(delay)
    try:
        await asyncio.sleep(delay)
    except asyncio.CancelledError:
        print(f"任务: {name}被取消了")
        raise

    print(f"任务: {name}结束")
    return f"任务: {name} 结果"



async def main_sync1():
    # 这种async内部有多个await其实就是串行
    res1 = await func("B", 2) # 注意: await交还事件循环, 是交给队列中的其他任务. await并不会加入队列, 只有gather或者创建task或者run(协程对象)才会加入队列是吧
    # 操作	                                是否创建 Task 入队	           说明
    # asyncio.create_task(coro)	            ✅ 创建 Task 入队	      立刻包成 Task，进就绪队列
    # asyncio.gather(coro1, coro2, ...)	    ✅ 每个协程包成 Task 入队	  内部 ensure_future
    # asyncio.run(coro)	                    ✅ 顶层协程包成 Task 入队	  建 loop，把 coro 作为主 Task 跑
    # await coro	                        ❌ 不创建新 Task	          在当前协程里"内联驱动"这个协程，不产生新 Task
    # await task	                        ❌ 不创建新 Task	          task 已经是 Task（之前 create_task 的），只是"等它完成"
    # await asyncio.sleep(1)	            ❌ 不创建 Task	          sleep 是可等待对象，挂起当前协程，不产生新 Task
    # await future	                        ❌ 不创建 Task	          future 已经是"等待对象"，挂起当前协程等它
    res2 = await func("A", 1)
    print(f"res1: {res1}")
    print(f"res2: {res2}")

async def main_sync2():
    # 这里是没有await的
    sync_obj21 = func("ivanl001", 2) # 执行后返回的是协程对象
    sync_obj22 = func("ivanl002", 2) # 执行后返回的是协程对象
    response = await asyncio.gather(sync_obj21, sync_obj22)
    print(f"执行结果是: {response}")

async def main_sync3():
    sync_obj21 = asyncio.create_task(func("ivanl001", 2)) # 执行后返回的是task对象, 入队等待开始执行
    sync_obj22 = asyncio.create_task(func("ivanl002", 2)) # 执行后返回的是task对象, 入队等待开始执行
    response = await asyncio.gather(sync_obj21, sync_obj22)
    print(f"执行结果是: {response}")

async def main_sync4():
    sync_obj41 = asyncio.create_task(func("ivanl001-----", 2)) # 执行后返回的是task对象, 入队等待开始执行
    sync_obj42 = asyncio.create_task(func("ivanl002-----", 2)) # 执行后返回的是task对象, 入队等待开始执行

    # 🔥如果不gather, 前面两个任务也是会直接执行的. 但是如果顶级任务执行完, 上面的任务就会直接被迫终止
    # await asyncio.gather(sync_obj21, sync_obj22)
    print("这里就不会有执行结果, 而且两个task虽然是异步, 但是没有结果等待, 会直接结束")

async def main_sync5():
    sync_obj41 = asyncio.create_task(func("ivanl001", 2)) # 执行后返回的是task对象, 入队等待开始执行
    sync_obj42 = asyncio.create_task(func("ivanl002", 1)) # 执行后返回的是task对象, 入队等待开始执行

    result = await asyncio.gather(sync_obj41, sync_obj42) # 🔥🔥 :这里的顺序是按照参数的顺序返回的结果哈, 而不是按照完成的先后
    # 🔥如果不gather, 前面两个任务也是会直接执行的. 但是如果顶级任务执行完, 上面的任务就会直接被迫终止
    print(f"这里就有结果: {result}")


if __name__ == '__main__':

    print(f"-" * 30 + " main_sync1这里是同步 " + "-"*30)
    start_time = time.time()
    sync_obj1 = main_sync1() # 执行后返回的是协程对象
    # run只能加顶级的协程对象
    asyncio.run(sync_obj1)  # 把协程对象放入到run中执行
    end_time = time.time()
    print(f"耗时: {end_time-start_time}")


    print(f"-" * 30 + " main_sync2这里是异步 " + "-"*30)
    start_time = time.time()
    main_sync2 = main_sync2()
    asyncio.run(main_sync2)  # 把协程对象放入到run中执行
    # await asyncio.gather(sync_obj21, sync_obj22)
    end_time = time.time()
    print(f"耗时: {end_time-start_time}")

    print(f"-" * 30 + " main_sync3这里是异步 " + "-" * 30)
    start_time = time.time()
    main_sync3 = main_sync3()
    asyncio.run(main_sync3)  # 把协程对象放入到run中执行
    # await asyncio.gather(sync_obj21, sync_obj22)
    end_time = time.time()
    print(f"耗时: {end_time - start_time}")

    print(f"-" * 30 + " main_sync4这里是异步 " + "-" * 30)
    start_time = time.time()
    main_sync4 = main_sync4()
    asyncio.run(main_sync4)  # 把协程对象放入到run中执行
    # await asyncio.gather(sync_obj21, sync_obj22)
    end_time = time.time()
    print(f"耗时: {end_time - start_time}")

    print(f"-" * 30 + " main_sync5这里是异步 " + "-" * 30)
    start_time = time.time()
    main_sync5 = main_sync5()
    asyncio.run(main_sync5)  # 把协程对象放入到run中执行
    # await asyncio.gather(sync_obj21, sync_obj22)
    end_time = time.time()
    print(f"耗时: {end_time - start_time}")
```

#### 2.4.3, 同步阻塞IO/超时时间设定

> 并不是所有的库都有异步支持, 遇到这样的, 就 `asyncio.to_thread()` 或者 `loop.run_in_executor()` 将阻塞代码交给线程池或进程池去执行，从而隔离阻塞，避免卡住主事件循环。

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 20:47
# @Author  : daniel
# @File    : a05_async_run_block_io_thread.py
# @Project : daniel_learning_code

"""
Description: 阻塞的任务(有些不支持协程的)代码交给线程处理
"""
import asyncio
import time


async def func(name, delay):
    print(f"任务 {name} 开始")
    # time.sleep(delay)        # 这种会阻塞io, 有些代码没有异步版本, 那就把他们丢到其他线程或者线程池里处理
    await asyncio.to_thread(time.sleep, delay) # 🔥🔥🔥: 这里把阻塞代码丢到其他线程执行

    # await asyncio.sleep(delay) # 这种不会阻塞io
    print(f"任务 {name} 结束")
    return "任务 {name} 结果"

async def main():
    task1 = asyncio.create_task(func("ivanl001", 2))
    task2 = asyncio.create_task(func("ivanl002", 2))
    result = await asyncio.gather(task1, task2)
    print(f"异步执行结果: {result}")

async def slow_task(name, delay):
    print(f"当前 {name} 开始")
    await asyncio.sleep(delay)
    print(f"当前 {name} 结束")
    return f"任务 {name} 结果"

async def main_timeout():
    try:

        task1 = asyncio.create_task( slow_task("0001", 1) )
        task2 = asyncio.create_task( slow_task("0002", 1) )
        task3 = asyncio.create_task( slow_task("0003", 3) )

        # # 任务必须在 2 秒内完成 # 🔥🔥🔥: 这里设置超时时间
        # result = await asyncio.gather(
        #     asyncio.wait_for(task1, timeout=2.0),
        #     asyncio.wait_for(task2, timeout=2.0),
        #     asyncio.wait_for(task3, timeout=2.0)  # 这个会超时
        # )

        # 三个任务并发，整体 2 秒内完成 # 🔥🔥🔥: 这里设置超时时间
        result = await asyncio.wait_for(
            asyncio.gather(task1, task2, task3),
            timeout=2.0
        )

        print(f"结果是: {result}")
    except asyncio.TimeoutError:
        print("任务超时！")


if __name__ == '__main__':
    print("----------main-------------")
    asyncio.run(main())
    print("----------main_timeout-------------")
    asyncio.run(main_timeout())

```

#### 2.4.5, async的url异步请求示例

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 21:16
# @Author  : daniel
# @File    : a05_async_sample.py
# @Project : daniel_learning_code

"""
Description: 
"""
import asyncio
import aiohttp
import time

# 需要安装 aiohttp: pip install aiohttp

async def fetch_url(session, url):
    print(f"当前开始请求: {url}")
    """异步请求一个URL并返回结果"""
    start_time = time.time()
    # async with 也是一种 awaitable 对象
    async with session.get(url) as response:
        # 在等待响应体时，让出 CPU
        await response.text() 
        response_time = time.time() - start_time
        print(f"当前开始请求完成: {url}")

        return f"{url} 耗时 {response_time:.2f}秒"

async def main():
    urls = [
        "https://www.baidu.com", 
        "https://quote.eastmoney.com/zixuan/?from=home",
        "https://chat.deepseek.com/"
    ]
    
    async with aiohttp.ClientSession() as session:
        # 并发请求：总耗时约为单个最慢请求的时间
        print("\n--- 并发请求 ---")
        start_time = time.time()
        tasks = [fetch_url(session, url) for url in urls]
        results = await asyncio.gather(*tasks)
        for result in results:
            print(result)
        print(f"并发总耗时: {time.time() - start_time:.2f}秒")

if __name__ == "__main__":
    asyncio.run(main())
```



### 2.5, 协程的基本原理

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 14:21
# @Author  : daniel
# @File    : a00_00_thread.py
# @Project : daniel_learning_code

"""
Description: GIL 确实影响 CPU 密集型，但不影响 IO 密集型
              关键事实：
                线程在等待 IO 时会释放 GIL（socket、file、time.sleep 等阻塞操作都会释放）
                所以 IO 密集型场景下，Python 多线程是能真正并发的，不是"单核轮流跑还要等时间片"

            那为啥IO密集型的情况下, 还是推荐协程呢:
                真正的原因是: 线程开销和数量上限
                不是"GIL 导致线程没用"，而是：
                维度	         线程（threading）	  协程（asyncio）
                每个单位内存	  ~8MB 栈（默认）	     ~几 KB
                上下文切换	    操作系统调度，微秒级	 	用户态，纳秒级
                能开多少	     几百~几千	          几万~几十万
                切换成本	     高（陷入内核）	      极低
                数据竞争	     需要锁	             单线程内，天然无锁

            核心差异：IO 密集型高并发（比如 1 万个连接）时，开 1 万个线程内存和调度都扛不住，而协程轻松搞定。
                    这才是协程好用的根本原因，不是"GIL 让线程变成串行"。

"""

import threading, time

import threading, time, multiprocessing


def io_task():
    time.sleep(1)  # 这里释放 GIL，其他线程能跑

def cpu_task():
    s = 0
    for i in range(500_000_000): # 这里是cpu密集计算, 无法释放GIL锁, 所以多线程无法发挥作用
        s += i
    return s

if __name__ == '__main__':

    print(f"-" * 20 + "io任务, 多线程, GIL会释放锁, 可以加速" + "-" * 20)
    start = time.time()
    ts = [threading.Thread(target=io_task) for _ in range(10)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    # ≈ 1 秒，不是 10 秒. 所以io密集操作, 是真正的多线程
    print(f"10个1s的任务多线程跑, 结果还是1s: {time.time() - start}")


    print(f"-" * 20 + "cpu任务, GIL无法释放锁, 无法实现加速" + "-" * 20)
    # 单线程
    start = time.time()
    cpu_task()
    print("单线程:", time.time()-start)

    # 2 线程（GIL 下应≈2倍）
    start = time.time()
    ts = [threading.Thread(target=cpu_task) for _ in range(2)]
    [t.start() for t in ts]; [t.join() for t in ts]
    print("2线程(因为有GIL, 所以多线程时间并不是单倍,而是几个线程就是几倍):", time.time()-start)

    # 2 进程（无 GIL，多核并行应≈1倍）
    start = time.time()
    # 也可以用进程池减少创建进程的成本
    ps = [multiprocessing.Process(target=cpu_task) for _ in range(2)]
    [p.start() for p in ps]
    [p.join() for p in ps]
    # 如果是10_000_000加和的话:
    # 这里进程的时间是: 0.4左右, 单线程是: 0.16, 2线程是: 0.28(单线程2倍)
    # 这个结果非常典型，而且恰好暴露了一个关键点：你的 cpu_task 循环太小了，小到进程创建/启动的开销盖过了并行收益。
    # 每次启动进程要 几十到上百毫秒, 你开 2 个进程，光启动就 ~0.2~0.4s，而计算本身才 0.16s
    print("2进程:", time.time()-start)
```

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/7 17:50
# @Author  : daniel
# @File    : a00_01_normal.py
# @Project : daniel_learning_code

"""
Description: 普通函数有一个特点：调用后就一直执行，直到函数结束或者发生异常。
             假设我们希望它执行到 B 的时候暂停，先让其他任务执行，然后再回来继续执行 C。
             普通函数做不到这种主动暂停和恢复。
             这个时候就需要协程
"""

def task():
    print("执行任务 A")
    print("执行任务 B") # 假设它很耗时, 这个时候, 效率就会低, 因为会卡在这里, 后面的代码无法执行
    print("执行任务 C")

task()
```

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/7 17:51
# @Author  : daniel
# @File    : a00_02_coroutine.py
# @Project : daniel_learning_code

"""
Description: 协程代码的简单实现
"""
from collections import deque

print("------------------------------------------1, 手动yield------------------------------------------")
# 方式1: yield: 暂停当前函数的执行。
#              保存当前执行状态，以便下次从这里继续。
#              注意：Python 的生成器（Generator）就是实现协程行为的一种机制。
#              它非常适合用来理解协程的暂停和恢复，但它还不是我们日常使用的完整 asyncio 协程模型。
def task():
    print("执行任务 A")
    yield

    print("执行任务 B")
    yield

    print("执行任务 C")
    yield

co = task()
print("第一次执行")
next(co)

print("第二次执行")
next(co)

print("第三次执行")
next(co)

# 关键：再 next 一次才触发耗尽
try:
    # gi_frame相当于是游戏存档, 走到哪一步, 状态是啥, 变量是啥,方便下次重新从对应位置启动
    print("耗尽前 gi_frame:", co.gi_frame)   # None ← 帧释放了
    next(co)
except StopIteration:
    print("已耗尽 StopIteration")
    print("耗尽后 gi_frame:", co.gi_frame)   # None ← 帧释放了

# 对象还在，只是不能再 next
print("对象还活着:", co)

del co   # 这时才真正回收对象
print("已 del")



print("------------------------------------------2, yield+队列------------------------------------------")
def task_a():
    for i in range(3):
        print(f"Task A 执行第 {i + 1} 次")
        yield

def task_b():
    for i in range(4):
        print(f"Task B 执行第 {i + 1} 次")
        yield


print("简单实现")
# 你的代码：
#   while True:
#       next(a)      ← 不管 a 准备好没，硬推
#       next(b)      ← 不管 b 准备好没，硬推
#   问题：一个 StopIteration 全停；没有 IO 等待；没有就绪队列
#
# 真实 asyncio：
#   事件循环 {
#       就绪队列 = [所有可运行的 Task]
#       while 就绪队列:
#           task = 就绪队列.pop()
#           task.step()          ← 内部 next()/send()，跑到下一个 await
#           if task 在等 IO:
#               注册到 selector（epoll/kqueue）
#           if IO 就绪:
#               把 task 放回就绪队列
#   }
#   优势：谁就绪跑谁；IO 不占 CPU；支持取消/超时/异常
a = task_a()
b = task_b()
while True:
    # try:
    #     next(a)
    #     next(b)
    # except StopIteration:
    #     # 问题：只要 next(a) 或 next(b) 任一抛 StopIteration，整个循环就 break，另一个生成器剩下的任务直接丢弃。
    #     # 如果说a/b都是3次, 就ok, 如果a是3次, b是4次, 那么a到第四次的时候, 就会break, b的第四次就无法执行了哈
    #     break
    a_done = b_done = False
    try:
        next(a)
    except StopIteration:
        a_done = True
    try:
        next(b)
    except StopIteration:
        b_done = True
    if a_done and b_done:
        break

print("使用队列")
# 你的版本：
#   就绪队列 → 取一个 → next() → 放回队尾 → 循环
#   特点：所有任务"平等轮转"，不管它是否真的就绪
#
# asyncio：
#   就绪队列 + 等待队列(IO/定时器) + selector(epoll/kqueue)
#   ├─ 从就绪队列取 Task，step()
#   ├─ Task 遇到 await future：
#   │     future 未完成 → 把 Task 挂到 future 的等待列表 → 不放回就绪队列
#   │     future 已完成 → 直接继续
#   ├─ selector 监听所有等待的 IO：
#   │     IO 就绪 → 把对应 Task 放回就绪队列
#   └─ 就绪队列空 → selector.select() 阻塞等待 IO
#   特点：谁就绪跑谁，IO 期间 CPU 空转被消除
# tasks = [task_a(), task_b()]
tasks = deque([task_a(), task_b()])
while tasks:
    # task = tasks.pop(0)    # 这里pop(0)是O(n), 速度会慢很多, 弹出后, 需要重新改变位置
    task = tasks.popleft()   # O(1), deque:  head → [块1] ⇄ [块2] ⇄ [块3] ← tail
    try:
        next(task)
        # 任务执行完再放回去, 方便以后重新迭代
        tasks.append(task)
    except StopIteration:
        pass


print("使用队列+传参")
ready = deque([task_a(), task_b()])   # 就绪队列
while ready:
    task = ready.popleft()
    try:
        # send 回传结果；yield 出来的值表示"在等什么"
        waiting_for = task.send(None)
        if waiting_for is None:
            ready.append(task)        # 空让出，立即就绪，放回
        else:
            # waiting_for 表示等某个 IO → 不放入就绪队列
            # 真实场景：注册到 selector，就绪时再 append 回来
            pass
    except StopIteration:
        pass

print("------------------------------------------3, async / await------------------------------------------")
import asyncio

async def task_a():
    print("A 开始")
    await asyncio.sleep(1)
    print("A 结束")

async def task_b():
    print("B 开始")
    await asyncio.sleep(1)
    print("B 结束")

# 同一个线程里, 可以交替
async def main():
    await asyncio.gather(task_a(), task_b())

asyncio.run(main())


print("------------------------------------------4, 自己实现一下协程代码------------------------------------------")
from collections import deque

def task_a():
    for i in range(3):
        print(f"A 执行第 {i} 次")
        yield

def task_b():
    for i in range(3):
        print(f"B 执行第 {i} 次")
        yield

# 1. 创建协程对象
tasks = deque([
    task_a(),
    task_b()
])

# # 2. 调度器
while tasks:
    # 取出一个协程
    task = tasks.popleft()
    try:
        # 执行协程，直到 yield
        next(task)

        # 暂停后放回队列末尾
        tasks.append(task)

    except StopIteration:
        # 协程执行完毕，不再放回队列
        pass
```



## 3, WSGI和ASGI

> WSGI（Web Server Gateway Interface）是 Python 最早的 Web 服务器与应用接口规范（2003 年提出），仅支持同步操作，主要解决早期 Python Web 框架（如 Flask、Django 旧版本）与服务器的兼容性问题，让同一应用可以运行在不同的 WSGI 服务器上（如 Gunicorn、uWSGI）。
>
> ASGI（Asynchronous Server Gateway Interface）是 WSGI 的异步升级版（2018 年提出），原生支持异步操作，同时兼容 WSGI。设计目标是解决 WSGI 无法高效处理异步任务（如 WebSocket、长轮询）的问题，为 FastAPI、Starlette 等异步框架提供标准接口。

### 3.1, WSGI 工作流程：

客户端发送请求 → WSGI 服务器接收 → 同步调用应用的 application(environ, start_response) 函数 → 应用处理后通过 start_response 返回响应 → 服务器转发响应。

整个过程是同步阻塞的，一个请求未处理完时，对应的线程 / 进程无法处理其他请求。

### 3.2, ASGI 工作流程：

客户端发送请求 → ASGI 服务器接收 → 将请求封装为事件（如 http.request） → 通过事件循环异步传递给应用 → 应用处理后返回事件（如 http.response） →  服务器转发响应。

等待 I/O 操作（如数据库查询）时，事件循环会切换到其他请求，实现非阻塞处理。

| 请求类型  | CPU 计算 | I/O 等待 | ASGI 效果                | 100个请求处理时间       |
| --------- | -------- | -------- | ------------------------ | ----------------------- |
| 高IO占比  | 0.01s    | 0.99s    | perfect                  | 0.01*100 + 0.99 = 1.99s |
|           | 0.1 秒   | 0.9 秒   | 非常适合                 | 0.1*100 + 0.9 =10.9s    |
|           | 0.5 秒   | 0.5 秒   | 有一定优势               | 0.5*100 + 0.5 =50.5     |
|           | 0.9 秒   | 0.1 秒   | 优势较小                 | 0.9*100 + 0.1 =90.1     |
| 高CPU占用 | 1 秒     | 0 秒     | 不适合单事件循环线程处理 | 1*100 + 0 = 100         |



### 3.3, 如何选择

Ø 若使用同步框架（如 Flask、Django 3.0 之前版本），需用WSGI服务器（如 Gunicorn）。

Ø 若使用异步框架（如 FastAPI、Starlette、Django 3.1+ 异步模式），需用 **ASGI 服务器（如 Uvicorn）**以发挥异步性能。

Ø 对于需要 实时通信（如 WebSocket 聊天、实时数据推送）的场景，必须使用 ASGI。

ASGI 被设计出来，就是为了处理 WSGI 搞不定的现代协议（如 WebSocket、HTTP/2）。它的核心机制完美匹配实时通信的需求：

- **连接是“持久”的**：在 ASGI 里，一个 WebSocket 连接会对应一个**存活到连接关闭**的“作用域（scope）”。应用可以一直持有这个连接，不像 WSGI 那样处理完请求就丢弃。
- **通信是“事件驱动”的**：ASGI 应用通过 `receive` 和 `send` 两个异步通道，与客户端进行**双向、多轮**的事件收发。服务器可以随时 `await send(...)` 推送消息，客户端发来的消息也会作为事件被 `receive` 到。这才是真正的“全双工”通信。

| 维度           | `def`（同步函数）                                  | `async def`（异步函数）                                 |
| :------------- | :------------------------------------------------- | :------------------------------------------------------ |
| 请求上限       | **并发靠"多线程"（有上限）**                       | **并发靠"协程交替"（几乎无上限）**                      |
|                |                                                    |                                                         |
| **执行位置**   | **丢到线程池**（`run_in_threadpool`）              | **主线程的 event loop** 里直接跑                        |
| **请求间关系** | 不同请求**跑在不同线程，真并行**（受 GIL 限制）    | 不同请求**跑在同一 loop，交替执行**                     |
| **并发单位**   | **线程**（线程池线程）                             | **协程/Task**（loop 调度）                              |
| **并发上限**   | **线程池大小**（默认 `min(32, cpu+4)`）            | **几乎无上限**（取决于内存/IO）                         |
| **适合场景**   | 纯计算、**只有同步库**（`requests`、同步 DB 驱动） | **IO 密集 + 有异步库**（`aiohttp`、`asyncpg`、`httpx`） |
| **写错后果**   | 用同步库但并发高 → **线程池耗尽，排队**            | **`async def` 里写同步阻塞** → **整个 loop 卡死**       |
| **高并发代价** | 线程池满 → **请求排队**                            | 协程轻量，**几万并发也能扛**                            |
|                |                                                    |                                                         |
| **本质**       | 普通同步函数，**不能 `await`**                     | 协程函数，**可 `await`**                                |
| **阻塞谁**     | 阻塞**线程池的某个线程**                           | **同步代码会阻塞整个 loop**；`await` 才让出             |
| **单请求内部** | **顺序阻塞**（`time.sleep` 占满线程）              | **`await` 让出，loop 跑别的**；同步阻塞会卡死 loop      |





## 4, fastapi

### 4.1, fastapi简单应用

> 这里有同步的案例和异步的案例

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/7 21:31
# @Author  : daniel
# @File    : main.py
# @Project : daniel_learning_code

"""
Description: fastapi入门
           启动方式: uvicorn main:app --reload
           文档地址: http://127.0.0.1:8000/docs
"""
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()

# ----------------------------同步api, 依次请求一个线程(线程池)----------------------------
@app.get("/")
def hello_world():
    return "hello world!"

# http://127.0.0.1:8000/student/1001?name=ivanl001
# id会优先从url里获取, 如果参数中也有, 是不认的哈
@app.get("/student/{id}")
def get_student(id, name):
    return {"id":id, "name":name}

# ----------------------------异步io请求 ----------------------------
@app.get("/async")
async def async_func():
    return "async_func"

# 这种写法是pydantic语法
class Item(BaseModel):
    name: str
    price: float

# # 这种才是python自带的写法
# class Item(): #  这里()
#     def __init__(self, name:str, price:float):
#         self.name = name
#         self.price = price

@app.post("/async/item/create")
async def item_create(item:Item):
    # 到数据库中创建商品
    return item


# uvicorn启动命令
# uvicorn main:app --reload

if __name__ == '__main__':
    uvicorn.run(
        app="main_no_router:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
```



### 3.2, fastapi添加路由分发

> 这里就一律先使用同步方法了

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 12:47
# @Author  : daniel
# @File    : main.py
# @Project : daniel_learning_code

"""
Description: fastapi入门
           启动方式: uvicorn main:app --reload
           文档地址: http://127.0.0.1:8000/docs
"""
import uvicorn
from fastapi import FastAPI

from a02_ai.a03_sgg_2605.a05_web.fastapi.routers import user, item

app = FastAPI()
app.include_router(user.router)
app.include_router(item.router)

if __name__ == '__main__':
    print(f'-'*10 + "start" + '-'*10)
    uvicorn.run(
        app="main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
    
    

    
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 12:50
# @Author  : daniel
# @File    : user.py
# @Project : daniel_learning_code

"""
Description: 
"""
from fastapi import APIRouter

router = APIRouter(
    prefix="/user",
    tags=["用户管理"]
)

@router.get("/")
def get_all_users():
    return {"message":"获取所有用户列表"}

@router.get("/{user_id}")
def get_user(user_id:int):
    return {"message":f"获取用户id为: {user_id}的用户"}
  
  
  

#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 12:50
# @Author  : daniel
# @File    : item.py
# @Project : daniel_learning_code

"""
Description: 
"""
from fastapi import APIRouter

router = APIRouter(
    prefix="/item",
    tags=["用户管理"]
)

@router.get("/")
def get_all_users():
    return {"message":"获取所有商品列表"}

@router.get("/{item_id}")
def get_user(item_id:int):
    return {"message":f"获取商品id为: {item_id}的商品"}
```



## 5, SQLAlchemy

> SQLAlchemy是Python中最成熟的ORM 之一，既支持简单的CRUD 操作，也能应对复杂的多表关联、事务管理等场景，且与FastAPI兼容性极佳，是生产环境的首选。

| **ORM工具**  | **特点**                                                     | **适用场景**                                     |
| ------------ | ------------------------------------------------------------ | ------------------------------------------------ |
| SQLAlchemy   | 功能全面，支持ORM和原生SQL，灵活度极高，文档丰富，生态完善。 | **中大型项目、复杂查询场景、需要跨数据库兼容。** |
| Django ORM   | 与 Django 框架深度绑定，开箱即用，简化 CRUD 操作，但灵活性较低。 | Django 框架开发的 Web 应用。                     |
| Tortoise-ORM | 异步 ORM，支持 async/await，与 FastAPI 等异步框架契合度高。  | 异步 Web 应用（如 FastAPI + 异步数据库驱动）。   |
| SQLModel     | 基于 SQLAlchemy 和 Pydantic，简化模型定义，兼顾 ORM 和数据验证。 | FastAPI 项目，追求模型定义简洁性。               |

> 之前用的pymysql相当于是底层的DBAPI
>
> SQLAlchemy是对不同的DBAPI的封装, 然后实现ORM对象关系映射, 从而在不写sql语句的情况下, 操纵数据库实现增删改查

<img src="./assets/image-20261108131134817.png" alt="image-20261108131134817" style="zoom:50%;" />

```python
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 22:44
# @Author  : daniel
# @File    : database_engine.py
# @Project : daniel_learning_code

"""
Description: 数据库引擎
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DATABASE_URL = "mysql+pymysql://root:dfjk@localhost:3306/fastapi_db"

engine = create_engine(
    DATABASE_URL,
    echo=True,          # 是否开启日志打印
    pool_pre_ping=True  # 连接前检查连接有效性, 避免连接失效
)

SessionFactory = sessionmaker(
    autoflush=False,
    bind=engine
)





#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 22:33
# @Author  : daniel
# @File    : base.py
# @Project : daniel_learning_code

"""
Description: 
"""
from sqlalchemy.ext.declarative import declarative_base

# 生成模型的积累, 所有的模型需要继承该类
Base = declarative_base()




#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 22:34
# @Author  : daniel
# @File    : models.py
# @Project : daniel_learning_code

"""
Description: 模型类
"""
from sqlalchemy import Column, Integer, String, Date, ForeignKey
from sqlalchemy.orm import relationship

from a02_ai.a03_sgg_2605.a05_web.a14_sqlalchemy.base import Base


class Department(Base):
    __tablename__ = "department"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(50), nullable=False, unique=True)
    location = Column(String(100))

    # 一对多关联员工：返回员工列表，显式指定外键（可选，但更清晰）
    # employees = relationship(
    #   "Employee",
    #   back_populates = "department",
    #    # 可选：级联删除（删除部门时自动删除下属员工，根据业务选择）
    #    # cascade="all, delete-orphan",
    #    # 可选：懒加载策略，优化查询性能
    #   lazy = "selectin"
    # )

class Employee(Base):
    __tablename__ = "employee"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(50), nullable=False)  # 姓名
    age = Column(Integer)                      # 年龄
    hire_date = Column(Date)                   # 入职日期
    # 添加外键约束，绑定到department.id
    department_id = Column(
      Integer,
      ForeignKey("department.id", ondelete="RESTRICT"),     # 禁止删除有员工的部门
      nullable = False     # 员工必须归属一个部门（根据业务可改为True，允许无部门）
    )

    # # 核心修正：多对一关联，指定uselist=False（返回单个部门对象）
    # department = relationship(
    #   "Department",
    #   back_populates = "employees",
    #   lazy = "joined"     # 可选：立即加载部门数据，减少查询次数, 避免 N+1
    # )
    
    
    
    
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 22:48
# @Author  : daniel
# @File    : main.py
# @Project : daniel_learning_code

"""
Description: 
"""
from datetime import date

from a02_ai.a03_sgg_2605.a05_web.a14_sqlalchemy.base import Base
from a02_ai.a03_sgg_2605.a05_web.a14_sqlalchemy.database_engine import engine, SessionFactory

# 在根据orm创建表的时候, 必须要提前把下面模型引用进来
from models import Department,Employee

# 创建表, 通过orm自动的去数据库中创建表. 这种一般不会用
def create_table():
    print(f"需要创建的表为: {Base.metadata.tables.keys()}")
    # # 在根据orm创建表的时候, 必须要提前把下面模型引用进来, 然后直接跑下面的方法就能在数据库中把表创建出来
    # from models import Department,Employee
    Base.metadata.create_all(bind=engine)
    print(f"{Base.metadata.tables.keys()}: 表创建成功")

def insert_data():
    db = SessionFactory()
    try:
        dept = Department(
            name="研发",
            location="北京"
        )
        db.add(dept)
        db.commit()
        db.refresh(dept) # 从数据库获取, 重新写入内存. 这里主要是拿id这种自动创建和自增的字段

        emp1 = Employee(
            name="ivanl001",
            age=30,
            hire_date=date(2023, 1, 1),
            department_id=dept.id
        )
        emp2 = Employee(
            name="ivanl0012",
            age=32,
            hire_date=date(2023, 1, 1),
            department_id=dept.id
        )

        # db.add(emp1)
        # db.add(emp2)
        db.add_all([emp1, emp2])
        db.commit()
        db.refresh(emp1)
        db.refresh(emp2)

        # ===================== 输出结果 =====================
        print(f"新增部门：ID={dept.id}，名称={dept.name}，位置={dept.location}")
        print(f"新增员工1：ID={emp1.id}，姓名={emp1.name}，所属部门={dept.name}")
        print(f"新增员工2：ID={emp2.id}，姓名={emp2.name}，所属部门={dept.name}")

        # 验证关联关系（通过 ORM 关联查询）
        print("\n【验证关联关系】")
        # 从员工查部门
        print(f"员工{emp1.name}的部门名称：{emp1.department.name}")

        # 从部门查员工
        dept_employees = dept.employees
        print(f"部门{emp1.name}的员工列表：{[emp.name for emp in dept_employees]}")

    except Exception as e :
        print(f"插入数据异常: {e}")
        db.rollback() # 出错时回滚
    finally:
        db.close()


def del_data(name):
    db = SessionFactory()
    try:
        emp = db.query(Employee).filter(Employee.name==name).first()
        if emp:
            db.delete(emp)
            db.commit()
            print(emp.name)
            print(f"员工{emp}已删除")
        else:
            print("未查到对应数据")
    except Exception as e:
        print(f"删除数据异常: {e}")
        db.rollback() # 出错时回滚
    finally:
        db.close()

def update_data(name):
    db = SessionFactory()
    try:
        emp = db.query(Employee).filter(Employee.name==name).first()
        if emp:
            emp.name = "ivanl00001"
            db.commit()
            print(emp.name)
            db.refresh(emp)
            print(f"员工{emp.name}已更新")
        else:
            print("未查到对应数据")
    except Exception as e :
        print(f"更新数据异常: {e}")
        db.rollback() # 出错时回滚
    finally:
        db.close()

def read_data():
  # 获取会话
  session = SessionFactory()
  try:
    # ======按主键查询 get========
    # 查询id=1的部门
    dept = session.get(Department,1)
    print(f"部门 ID=1：{dept.name}（{dept.location}）")

    # ======过滤（filter）查询========
    # 查询研发部的所有员工
    rd_employees = session.query(Employee).filter(
      Employee.department_id == 1 # 按部门ID过滤
    ).all()
    print("研发部员工：", [emp.name for emp in rd_employees]) # 输出：['张三']

    # 查询年龄>30的员工
    old_employees = session.query(Employee).filter(Employee.age > 30).all()
    print("年龄>30的员工：", [emp.name for emp in old_employees]) # 输出：['张三', '王五']

    # ======逻辑运算（and_/or_）查询========
    from sqlalchemy import and_, or_

    # 年龄30-40且属于研发部的员工（and_）
    emp = session.query(Employee).filter(
      and_(Employee.age.between(30, 40), Employee.department_id == 1)
    ).first()
    print("符合条件的员工：", emp.name) # 输出：张三

    # 属于市场部或年龄>32的员工（or_）
    emps = session.query(Employee).filter(
      or_(Employee.department_id == 2, Employee.age > 32)
    ).all()
    print("符合条件的员工：", [emp.name for emp in emps]) # 输出：['张三', '王五']

    # ======表连接（join）查询========
    # 内连接：查询员工及其所属部门名称
    # 语法：query(主表, 关联表).join(关联表, 连接条件)
    result = session.query(Employee, Department).join(
      Department, Employee.department_id == Department.id
    ).all()

    for emp, dept in result:
      print(f"员工 {emp.name} 属于 {dept.name}")
    # 输出：
    # 员工 张三 属于 研发部
    # 员工 王五 属于 市场部

    # ======预加载关联数据（joinedload）查询========
    from sqlalchemy.orm import joinedload

    # 加载员工时同时加载部门信息（避免多次查询）
    employees = session.query(Employee).options(
      joinedload(Employee.department) # 预加载关联的 department
    ).all()

    # 直接访问关联数据，不会触发新查询
    for emp in employees:
      print(f"{emp.name} 的部门：{emp.department.name}")
    # 输出：
    # 张三 的部门：研发部
    # 王五 的部门：市场部

    # ======子查询（subquery）========
    from sqlalchemy import func
    #子查询：统计每个部门的员工数，再查询员工数>0的部门
    # 步骤1：创建子查询（统计部门员工数）
    dept_emp_count = session.query(
      Employee.department_id,
      func.count(Employee.id).label("count") # 别名 count
    ).group_by(Employee.department_id).subquery() # 转为子查询

    # 步骤2：主查询（关联子查询结果）
    depts = session.query(Department).join(
      dept_emp_count, Department.id == dept_emp_count.c.department_id
    ).filter(dept_emp_count.c.count > 0).all() # 筛选员工数>0的部门

    print("有员工的部门：", [dept.name for dept in depts]) # 输出：['研发部', '市场部']
    
    # ======去重（distinct）========
    # 查询所有有员工的部门位置（去重）
    locations = session.query(Department.location).join(
      Employee
    ).distinct().all() # distinct() 去重

    print("部门位置：", [loc[0] for loc in locations]) # 输出：['北京', '广州']

    # ======结果获取（first/all）========
    # first()：返回第一条结果（适合唯一查询）
    first_emp = session.query(Employee).first()
    print("第一个员工：", first_emp.name) # 输出：张三

    # all()：返回所有结果（列表）
    all_depts = session.query(Department).all()
    print("所有部门：", [dept.name for dept in all_depts]) # 输出：['研发部', '市场部']

  except Exception as e:
    session.rollback() # 出错时回滚
    print(f"查询失败：{e}")
  finally:
    session.close() # 关闭会话

if __name__ == '__main__':
    # print("创建表")
    # create_table()
    print("====================sqlalchemy的使用====================")
    # insert_data()
    # del_data("ivanl0012")
    # update_data("ivanl0012")
    read_data()
    
    
    
    
    

    
    
#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/8 23:58
# @Author  : daniel
# @File    : a17_fastapi_sqlalchemy.py
# @Project : daniel_learning_code

"""
Description: 综合案例
"""

# main.py
import uvicorn
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session

from models import Department, Employee
from database_engine import SessionFactory, engine

app = FastAPI()

# 依赖项：获取数据库会话
def get_db():
  db = SessionFactory()
  try:
    yield db
  finally:
    db.close()

# 部门相关接口
@app.post("/departments/")
def create_department(name: str, location: str, db: Session = Depends(get_db)):
  db_department = Department(name=name, location=location)
  db.add(db_department)
  db.commit()
  db.refresh(db_department)
  return db_department

@app.get("/departments/")
def read_departments(db: Session = Depends(get_db)):
  result = db.query(Department).all()
  return result

@app.get("/departments/{department_id}")
def read_department(department_id: int, db: Session = Depends(get_db)):
  department = db.query(Department).filter(Department.id == department_id).first()
  if not department:
    raise HTTPException(status_code=404, detail="Department not found")
  return department

if __name__ == "__main__":
  # 直接在代码中启动uvicorn服务器
  uvicorn.run(
    app="a17_fastapi_sqlalchemy:app",    # 指定要运行的FastAPI应用实例
    host="0.0.0.0", # 允许外部访问（本地可通过127.0.0.1或localhost访问）
    port=8000,   # 端口号
    reload=True  # 开发模式：代码修改后自动重启（生产环境需去掉）
)
```



