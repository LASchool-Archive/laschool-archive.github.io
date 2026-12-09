# Adding photos and documents

Many photos, programs and project reports from the LASchool were never saved by the
Internet Archive. If you have any, please add them.

## Photos

1. Open the folder for your school's year in [`contributions/`](contributions/), for example
   [`contributions/2013`](contributions/2013).
2. Click **Add file → Upload files** and drag your photos in (JPG or PNG).
3. Write a short note, such as "Photos from the Itacaré excursion, by Ana", and click
   **Propose changes**, then **Create pull request**.

GitHub makes a copy for you automatically; you don't need to install anything. Once the
pull request is merged, the photos appear in that year's gallery on
https://laschool-archive.github.io/.

Please only share photos you took or have permission to share, and leave out any photo
someone might not want public.

## Corrections and other material

- **Name, institution or country wrong on the People page?** [Open an issue](https://github.com/LASchool-Archive/laschool-archive.github.io/issues/new)
  with the year and the correction.
- **Programs, posters, project reports, the 2012 student list?** Open an issue and attach the
  file, or upload it to the year's `contributions/` folder.
- **No GitHub account?** Email the files to one of the organizers and they will add them.

## For maintainers

After merging contributions, rebuild and push:

```sh
python3 scripts/build_hub.py
git add -A && git commit -m "Add contributed photos" && git push
```
