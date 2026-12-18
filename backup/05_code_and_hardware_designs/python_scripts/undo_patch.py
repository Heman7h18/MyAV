import re

file_path = '/home/avgarde/miniconda3/envs/sdr_env/lib/python3.9/site-packages/gnuradio/filter/filter_design.py'

with open(file_path, 'r') as f:
    content = f.read()

crosshair_code = """
    def add_crosshair(self, plot_widget):
        import pyqtgraph as pg
        vLine = pg.InfiniteLine(angle=90, movable=False)
        hLine = pg.InfiniteLine(angle=0, movable=False)
        plot_widget.addItem(vLine, ignoreBounds=True)
        plot_widget.addItem(hLine, ignoreBounds=True)
        
        label = pg.TextItem(anchor=(0, 1), color=(255, 255, 255), fill=(0, 0, 0, 150))
        plot_widget.addItem(label)
        
        def mouseMoved(evt):
            pos = evt[0]
            if plot_widget.sceneBoundingRect().contains(pos):
                mousePoint = plot_widget.plotItem.vb.mapSceneToView(pos)
                vLine.setPos(mousePoint.x())
                hLine.setPos(mousePoint.y())
                label.setText(f"X: {mousePoint.x():.2f}\\nY: {mousePoint.y():.2f}")
                label.setPos(mousePoint.x(), mousePoint.y())
                
        proxy = pg.SignalProxy(plot_widget.scene().sigMouseMoved, rateLimit=60, slot=mouseMoved)
        if not hasattr(plot_widget, 'proxies'):
            plot_widget.proxies = []
        plot_widget.proxies.append(proxy)

"""

init_hook = "        self.mplots['mTIME'] = self.gui.mtimePlot\n"
init_add = """
        for p in self.plots.values():
            if p is not None:
                self.add_crosshair(p)
        for p in self.mplots.values():
            if p is not None:
                self.add_crosshair(p)
"""

if "def add_crosshair" in content:
    content = content.replace(crosshair_code + "    def set_plotselect(self):", "    def set_plotselect(self):")
    content = content.replace(init_hook + init_add, init_hook)
    
    with open(file_path, 'w') as f:
        f.write(content)
    print("Crosshair patch undone.")
else:
    print("Crosshair patch not found.")
