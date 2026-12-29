"""Choose local file picker folders without changing the process working directory."""
from pathlib import Path


def recent_projects(settings):
    return settings.value('recent_projects',[],type=list)[:10]


def remember_import(settings,kind,path,related=''):
    folder=Path(path).absolute().parent
    settings.setValue('imports/'+kind,str(folder))
    if kind in ('subtitle','translation'):
        together=bool(related) and folder==Path(related).absolute().parent
        settings.setValue('imports/'+kind+'_together',together)


def import_folder(settings,kind,related='',*alternatives):
    """Follow an episode folder when the last pair of files was co-located."""
    context=[Path(p).parent for p in (related,*alternatives) if p]
    projects=[Path(p).parent for p in recent_projects(settings) if p]
    if kind=='project':
        candidates=projects+context
    else:
        last=settings.value('imports/'+kind,'',type=str)
        follow=settings.value('imports/'+kind+'_together',False,type=bool)
        candidates=[]
        if follow and related:candidates.append(Path(related).parent)
        if last:candidates.append(Path(last))
        candidates.extend(context+projects)
        for other in ('subtitle','media'):
            previous=settings.value('imports/'+other,'',type=str)
            if previous:candidates.append(Path(previous))
    for directory in dict.fromkeys(candidates):
        try:
            if directory.is_absolute() and directory.is_dir():return str(directory)
        except (OSError,ValueError):
            continue
    return str(Path.home())
