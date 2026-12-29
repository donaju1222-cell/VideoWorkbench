# 测试分类

保留当前产品的领域、Library、文件安全、队列、播放、比较、编码、发布回归测试。phase命名不自动表示过期；仍覆盖当前接口的测试继续保留。

六个候选索引/只读桥接实验测试已归档到 archive/history-pre-rc5.zip，关联旧桥接实现同时归档。没有为取得全绿而删除当前产品失败断言。

运行：python -m pytest tests。GUI/原生集成测试需要Windows和已恢复的固定依赖，隔离运行使用 scripts/run_isolated_test.py。产物只能放 test-output/<任务>/，不要复制生产库或真实媒体。
